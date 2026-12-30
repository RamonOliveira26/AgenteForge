"""Optional boundary for an existing, empty and explicitly approved namespace."""

import argparse
import json
import os
import subprocess

from preflight import Target, load, preflight, query


def bootstrap(target: Target, apply: bool) -> None:
    if preflight(target)["status"] != "PASS":
        raise PermissionError("Preflight blocked")
    cfg = load()
    if cfg.fingerprint() != os.getenv("AF_APPROVED_CONFIG_SHA256"):
        raise PermissionError("Target changed")
    d = cfg.staging if target == "staging" else cfg.production
    if query(
        "kubectl",
        "--context",
        d.context,
        "-n",
        d.namespace,
        "get",
        "deployment,pods,job",
        "-o",
        "name",
    ):
        raise PermissionError("Expected an empty workload namespace")
    if apply and os.getenv("AF_BOOTSTRAP_APPROVED") != target:
        raise PermissionError("No bootstrap approval")
    subprocess.run(
        [
            "helm",
            "install",
            "af-boundary",
            "deploy/bootstrap",
            "--kube-context",
            d.context,
            "-n",
            d.namespace,
            *([] if apply else ["--dry-run=server"]),
        ],
        timeout=150,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, choices=["staging", "production"])
    parser.add_argument("--apply", action="store_true")
    a = parser.parse_args()
    try:
        bootstrap(a.target, a.apply)
        print(json.dumps({"status": "APPLIED" if a.apply else "DRY_RUN", "target": a.target}))
    except (OSError, subprocess.SubprocessError, ValueError):
        print(json.dumps({"status": "BLOCKED", "target": a.target}))
        raise SystemExit(2)
