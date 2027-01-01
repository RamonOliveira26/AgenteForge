"""Shared CLI and protected-workflow entry point for digest-bound deployment."""

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import urlsplit

import httpx
from artifacts import verify
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from oci import digest, encode
from preflight import Destination, Target, load, preflight, query
from rollout_lab import references, verified_chart
from tracking import atomic, git, lock


def authorized(target: Target, path: Path) -> tuple[Destination, dict[str, Any], Path]:
    if preflight(target)["status"] != "PASS":
        raise PermissionError("No confirmed destination")
    cfg = load()
    dest = cfg.staging if target == "staging" else cfg.production
    if (
        cfg.fingerprint() != os.getenv("AF_APPROVED_CONFIG_SHA256")
        or os.getenv("AF_ENVIRONMENT") != target
    ):
        raise PermissionError("Unexpected scope")
    expiry = datetime.fromisoformat(os.environ["AF_KUBE_CREDENTIAL_VALID_UNTIL"])
    if (
        not timedelta(minutes=42 if target == "production" else 12)
        < expiry - datetime.now(UTC)
        <= timedelta(hours=1)
    ):
        raise PermissionError("Short-lived deployment identity required")
    sha = git("rev-parse", "HEAD")
    if git("status", "--porcelain") or sha != os.environ["AF_TRUSTED_REVISION"]:
        raise ValueError("Checkout changed")
    pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(os.environ["AF_BUILDER_TRUST"]))
    manifest = verify(
        json.loads(path.read_bytes()),
        pub,
        os.environ["AF_BUILDER_ID"],
        sha,
        cfg.registry,
        lab=False,
    )
    if digest(encode(manifest)) != os.environ["AF_APPROVED_MANIFEST"]:
        raise PermissionError("Wrong authorized digest")
    chart = path.parent / "agentforge.tgz"
    verified_chart(chart, manifest)
    return dest, manifest, chart


def settings(
    target: Target, d: Destination, manifest: dict[str, Any], workers: int
) -> dict[str, Any]:
    return {
        "images": references(manifest),
        "profile": target,
        "labAuth": False,
        "replicas": {"worker": workers},
        "bindings": {name:d.secret_refs[name] for name in ("runtime","migration","oidc","session","model")},
          "issuer":d.oidc_issuer,
        "edge": {
            "enabled": True,
            "host": urlsplit(d.url).hostname,
            "tlsSecret": d.secret_refs["tls"],
        },
    }


def receipt_path(target: Target, manifest: dict[str, Any]) -> Path:
    return Path(".agentforge/deploy") / target / (digest(encode(manifest))[7:] + ".json")


def rollout(
    target: Target,
    d: Destination,
    chart: Path,
    manifest: dict[str, Any],
    name: str,
    values: dict[str, Any],
) -> dict[str, Any]:
    k = ["kubectl", "--context", d.context, "--namespace", d.namespace]
    h = ["helm", "--kube-context", d.context, "--namespace", d.namespace]
    if (
        query(*k, "get", "namespace", "kube-system", "-o", "jsonpath={.metadata.uid}")
        != d.cluster_uid
    ):
        raise PermissionError("Cluster changed")
    previous = json.loads(query(*h, "list", "-a", "-o", "json", "--filter", "^" + name + "$"))
    with TemporaryDirectory() as tmp:
        options = Path(tmp) / "values.json"
        options.write_bytes(encode(values))
        args = [name, str(chart), "-f", str(options)]
        rendered = query(*h, "template", *args)
        check = subprocess.run(
            [*k, "diff", "-f", "-"],
            input=rendered,
            text=True,
            timeout=120,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        if check.returncode not in (0, 1):
            raise ValueError("Diff failed")
        snapshot = job(d, "agentforge-backup", "af-backup-", manifest)
        record = {
            "target": target,
            "revision": manifest["revision"],
            "manifest": digest(encode(manifest)),
            "previous": previous,
            "rendered": digest(rendered.encode()),
            "diff_sha256": digest(check.stdout.encode()),
            "backup": snapshot,
            "at": datetime.now(UTC).isoformat(),
            "status": "PREPARED",
            "namespace": d.namespace,
        }
        atomic(receipt_path(target, manifest), record)
        subprocess.run(
            [*h, "upgrade", "--install", *args, "--wait", "--wait-for-jobs", "--timeout", "8m"],
            timeout=540,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return record


def smoke(d: Destination, manifest: dict[str, Any]) -> None:
    with httpx.Client(
        base_url=d.url, timeout=15, trust_env=False, follow_redirects=False
    ) as client:
        resp = client.get("/version")
        resp.raise_for_status()
        info = resp.json()
        if (info.get("revision"), info.get("version")) != (
            manifest["revision"],
            manifest["version"],
        ):
            raise ValueError("Different version served")
        client.get("/readyz").raise_for_status()
        login = client.get("/api/v1/auth/login")
        if login.status_code not in (302, 303, 307) or not login.headers["location"].startswith(
            d.oidc_issuer.rstrip("/") + "/"
        ):
            raise ValueError("Unexpected identity endpoint")


def stage(path: Path) -> None:
    d, manifest, chart = authorized("staging", path)
    receipt = receipt_path("staging", manifest)
    if receipt.exists():
        prior = json.loads(receipt.read_bytes())
        if prior["status"] != "VERIFIED" or prior["namespace"] != d.namespace:
            raise PermissionError("Reconcile interrupted rollout")
        smoke(d, manifest)
        return
    record = rollout("staging", d, chart, manifest, "forge", settings("staging", d, manifest, 1))
    smoke(d, manifest)
    proof = job(d, "agentforge-acceptance", "af-accept-", manifest)
    record.update(status="VERIFIED", acceptance=proof)
    atomic(receipt, record)


def job(d: Destination, template: str, prefix: str, manifest: dict[str, Any]) -> str:
    k = ["kubectl", "--context", d.context, "--namespace", d.namespace]
    name = prefix + manifest["revision"][:12]
    previous = query(*k, "get", "job", name, "--ignore-not-found", "-o", "name")
    if not previous:
        query(*k, "create", "job", name, "--from=cronjob/" + template, "-o", "name")
    wait_seconds = (
        1500 if prefix == "af-accept-" and os.getenv("AF_ENVIRONMENT") == "production" else 300
    )
    subprocess.run(
        [*k, "wait", "--for=condition=Complete", "job/" + name, f"--timeout={wait_seconds}s"],
        timeout=wait_seconds + 20,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    data = json.loads(query(*k, "get", "configmap", name, "-o", "json"))["data"]
    if (
        data["manifest"] != digest(encode(manifest))
        or data["status"] != "PASS"
        or data["cluster"] != d.cluster_uid
    ):
        raise PermissionError("No matching job receipt")
    if (
        not timedelta(0)
        <= datetime.now(UTC) - datetime.fromisoformat(data["at"])
        < timedelta(hours=1)
    ):
        raise PermissionError("Stale job receipt")
    checks = (
        {"backup", "restore"}
        if prefix == "af-backup-"
        else {"oidc", "model_real", "telemetry", "isolation", "approval", "usage", "sse"}
    )
    if any(data.get(i) != "PASS" for i in checks):
        raise PermissionError("Incomplete job checks")
    return digest(encode(data))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["staging", "production"])
    parser.add_argument("--manifest", type=Path, required=True)
    a = parser.parse_args()
    try:
        with lock():
            from promotion import promote

            promote(a.manifest, a.target)
    except (
        KeyError,
        ValueError,
        OSError,
        TypeError,
        IndexError,
        subprocess.SubprocessError,
        httpx.HTTPError,
    ):
        print(
            json.dumps(
                {
                    "target": a.target,
                    "status": "BLOCKED",
                    "reason": "verification_or_rollout_incomplete",
                }
            )
        )
        return 2
    print(json.dumps({"target": a.target, "status": "VERIFIED"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
