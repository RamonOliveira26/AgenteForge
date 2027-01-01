"""Audit the local freeze. Publication relies on independent, authorized evidence."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from check_docs import check
from check_freeze import contract
from history import audit, parse
from preflight import load
from tracking import atomic, git, utc


def verify_contracts(through: int, candidate: bool) -> dict[str, Any]:
    result = audit(Path.cwd(), through, candidate=candidate)
    if not candidate and git("status", "--porcelain"):
        raise ValueError("Clean checkout required")
    if candidate:
        if through not in {98, 99} or not git("diff", "--cached", "--name-only"):
            raise ValueError("Stage candidate for review")
        if git("diff", "--name-only") or git("ls-files", "--others", "--exclude-standard"):
            raise ValueError("All candidate changes must be reviewed")
        result["candidate_tree"] = git("write-tree")
    check()
    contract()
    subprocess.run([sys.executable, "scripts/check_ci.py"], check=True)
    subprocess.run([sys.executable, "-m", "scripts.schema", "--check"], check=True)
    migrations = sorted(Path("packages/storage/versions").glob("[0-9]*.py"))
    if [p.name[:4] for p in migrations] != [f"{i:04}" for i in range(1, 34)]:
        raise ValueError("Migration inventory")
    cfg = load()
    result["configuration"] = cfg.fingerprint()
    result["pending"] = [
        k
        for k in ("publish_artifacts", "deploy_staging", "deploy_production", "publish_release")
        if not cfg.permissions.get(k, False)
    ]
    if not cfg.registry:
        result["pending"].append("registry")
    if not cfg.models.primary:
        result["pending"].append("models.primary")
    if not cfg.license:
        result["pending"].append("distribution terms")
    for target in ("staging", "production"):
        if not getattr(cfg, target).oidc_issuer:
            result["pending"].append(target)
    result.update(at=utc(), publication_authorized=False)
    return result


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--through", type=parse, default=100)
    args.add_argument("--candidate", action="store_true")
    opts = args.parse_args()
    proof = verify_contracts(opts.through, opts.candidate)
    subprocess.run(
        [sys.executable, "scripts/af", "release", "plan", "--version", "1.0.0"], check=True
    )
    atomic(Path(".agentforge/release-check.json"), proof)
    print(json.dumps(proof, indent=2))
