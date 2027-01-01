"""Lint, render, server-validate and exercise a real Helm installation."""

import json
import subprocess
from pathlib import Path
from typing import Any

from kube_lab import CHART, Lab, cluster, database, execute, import_storage
from tracking import atomic


def render() -> None:
    execute("helm", "lint", CHART, "--strict")
    for profile in ("local", "staging", "production"):
        args = ["helm", "template", "forge", CHART, "-f", CHART + "/values-" + profile + ".yaml"]
        if profile != "local":
            args.extend(["--set","edge.enabled=true,edge.host=forge.example.org,issuer=https://login.example.org/realms/approved"])
            invalid = subprocess.run(args, capture_output=True, check=False)
            assert invalid.returncode and b"require repository and digest" in invalid.stderr
            for role in ("api", "worker", "migrate", "web"):
                args.extend(
                    [
                        "--set-string",
                        f"images.{role}=registry.invalid/forge/{role}@sha256:" + "1" * 64,
                    ]
                )
        rendered = execute(*args)
        if profile != "local":
            assert rendered.count("name: AF_APPROVED_ISSUER")==1
            assert rendered.count("name: AF_LOCAL_DIGEST")==2
            assert rendered.count("name: AF_SESSION_SECRET")==1
            assert "AF_RUNTIME_PASSWORD" not in rendered
            missing=subprocess.run(args+["--set-string","issuer="],capture_output=True,check=False)
            assert missing.returncode and b"approved issuer" in missing.stderr
        assert "kind: Secret\n" not in rendered and "postgresql://" not in rendered
        assert rendered.count("kind: Job\n") == 1 and rendered.count("kind: Deployment\n") == 3
        assert (
            rendered.count("readOnlyRootFilesystem: true") == 4
            and rendered.count("runAsNonRoot: true") == 4
        )


def install(lab: Lab, assets: dict[str, Any], ns: str = "forge", *, tls:bool=False) -> dict[str, Any]:
    values = lab.folder / (ns + ".json")
    values.write_text(
        json.dumps({"images": {name: value["image"] for name, value in assets.items()}})
    )
    args = ["forge", CHART, "-f", CHART + "/values-local.yaml", "-f", str(values)]
    if tls:
        args.extend(["--set","edge.enabled=true"])
    rendered = lab.helm("template", *args, ns=ns)
    lab.kubectl("apply", "--dry-run=server", "--validate=strict", "-f", "-", data=rendered, ns=ns)
    try:
        lab.helm("install", *args, "--wait", "--wait-for-jobs", "--timeout", "6m", ns=ns)
    except RuntimeError:
        print(lab.kubectl("get", "pods", ns=ns))
        print(lab.kubectl("get", "events", "--sort-by=.lastTimestamp", ns=ns)[-2400:])
        raise
    job = json.loads(lab.kubectl("get", "jobs", "-o", "json", ns=ns))["items"]
    assert (
        len(job) == 1 and job[0]["status"]["succeeded"] == 1 and not job[0]["status"].get("failed")
    )
    result = lab.kubectl(
        "exec",
        "db",
        "--",
        "psql",
        "-U",
        "forge",
        "-XAtq",
        "-c",
        "SELECT version_num FROM alembic_version",
        ns=ns,
    )
    assert result >= "0033"
    workloads = json.loads(lab.kubectl("get", "deployment", "-o", "json", ns=ns))["items"]
    assert len(workloads) == 3 and all(d["status"]["readyReplicas"] == 1 for d in workloads)
    return {"migration": result, "workloads": 3, "completed_jobs": 1}


def drain(lab: Lab) -> None:
    old = lab.kubectl(
        "get",
        "pods",
        "-l",
        "app.kubernetes.io/component=worker",
        "-o",
        "jsonpath={.items[0].metadata.uid}",
    )
    lab.kubectl("rollout", "restart", "deployment/forge-worker")
    lab.kubectl("rollout", "status", "deployment/forge-worker", "--timeout=150s")
    lab.kubectl("wait", "--for=condition=Available", "deployment/forge-worker", "--timeout=120s")
    pods = json.loads(
        lab.kubectl("get", "pods", "-l", "app.kubernetes.io/component=worker", "-o", "json")
    )["items"]
    assert any(
        p["metadata"]["uid"] != old and p["status"]["containerStatuses"][0]["ready"] for p in pods
    )
    events = json.loads(lab.kubectl("get", "events", "-o", "json"))["items"]
    assert any(e["reason"] == "Killing" and e["involvedObject"]["uid"] == old for e in events)


def main() -> None:
    from build_images import build

    render()
    assets = build()
    with cluster() as lab:
        import_storage(lab)
        lab.load(*(i["image"] for i in assets.values()))
        database(lab)
        result = install(lab, assets)
        drain(lab)
        atomic(
            Path(".agentforge/evidence/082/chart.json"),
            {**result, "worker_replaced": True, "profile": "lab"},
        )
    print(
        "Strict rendering, isolated installation, single migration, readiness and worker termination passed"
    )


if __name__ == "__main__":
    main()
