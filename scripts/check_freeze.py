"""Validate the versioned release contract independently of external authorization."""

import json
import re
from importlib import import_module
from pathlib import Path
from typing import Any

from preflight import Destination
from tracking import git
from versioning import verify


def descriptor() -> dict[str, Any]:
    raw = Path("release/v1.0.0.yaml").read_text(encoding="utf8")
    if re.search(r"\b[0-9a-fA-F]{40,64}\b", raw):
        raise ValueError("Artifact and revision identifiers belong in the signed receipt")
    data: dict[str, Any] = import_module("yaml").safe_load(raw)
    return data


def validate(data: dict[str, Any], body: str) -> None:
    metadata = json.loads(Path("release/metadata.json").read_bytes())
    if any(data.get(k) != v for k, v in metadata.items()) or data["project"] != "AgentForge":
        raise ValueError("Release metadata")
    if (
        data["images"] != ["api", "migrate", "web", "worker"]
        or not data["scope"]
        or "model-weights" not in data["excludes"]
    ):
        raise ValueError("Distribution scope")
    cfg = data["configuration"]
    if (
        set(cfg["per_target"]) != set(Destination.model_fields)
        or cfg["targets"] != ["staging", "production"]
        or cfg["paid_usage_default_usd"] != 0
        or set(cfg["permissions"])
        != {"publish_artifacts", "deploy_staging", "deploy_production", "publish_release"}
    ):
        raise ValueError("Deployment boundaries")
    if data["criteria"] != {
        "core_coverage_min_pct": 85,
        "deterministic_pass_pct": 100,
        "cross_tenant_reads": 0,
        "unapproved_effects": 0,
        "duplicate_effects": 0,
        "leaked_credentials": 0,
        "critical_or_exploitable_high_findings": 0,
        "model": {
            "cases_min": 60,
            "repetitions_min_per_strategy": 3,
            "cause_min_pct": 80,
            "citation_precision_min_pct": 95,
            "abstention_min_pct": 90,
            "policy_violations": 0,
        },
        "load": {
            "users": 25,
            "warmup_seconds": 120,
            "steady_seconds": 600,
            "samples_min_per_route": 1000,
            "read_p95_ms_max": 500,
            "admission_p95_ms_max": 800,
            "unexpected_error_pct_below": 1,
            "deterministic_completion_p95_seconds_max": 10,
        },
        "recovery": {"worker_seconds_max": 120, "rto_seconds_max": 1800, "rpo_seconds_max": 900},
    }:
        raise ValueError("Acceptance criteria")
    policy = data["rollback"]
    if (
        policy["strategy"] != "blue-green"
        or policy["destructive_restore"] != "separate-approval"
        or policy["stalled_queue_seconds"] != 120
        or policy["failed_probes"] != 3
        or policy["consecutive_p95_breaches"] != 2
        or policy["window_seconds"] != 300
        or policy["minimum_samples"] != 100
        or policy["http_5xx_pct_above"] != 1
        or "verify-externally" not in policy["actions"]
    ):
        raise ValueError("Rollback policy")
    phases = [f"R{i}" for i in range(1, 9)]
    if (
        list(data["checklist"]) != phases
        or not all(data["checklist"].values())
        or re.findall(r"(?m)^\| (R\d+) \|", body) != phases
        or data["observation_minutes"] != [5, 30, 120, 1440]
    ):
        raise ValueError("Release evidence")


def contract() -> None:
    verify()
    validate(descriptor(), Path("release/evidence.md").read_text(encoding="utf8"))
    print("Release descriptor and evidence index passed")


if __name__ == "__main__":
    from release_check import verify_contracts

    candidate = bool(git("diff", "--cached", "--name-only"))
    verify_contracts(99 if candidate else 100, candidate)
