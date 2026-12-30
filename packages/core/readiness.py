"""Evidence must be endorsed by an independently configured verifier."""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Scope = Literal["lab", "staging", "production"]
VERSION = "gate-1"


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True, strict=True)
    environment: Scope
    revision: str = Field(pattern="^[a-f0-9]{40}$")
    manifest: Digest
    version: Literal["1.0.0"] = "1.0.0"


class Evidence(Target):
    test_version: str
    check: str
    issued: AwareDatetime
    expires: AwareDatetime
    samples: int = Field(ge=0)
    report_sha256: Digest
    scope: str = Field(pattern=r"^[a-zA-Z0-9._/-]{1,120}$")
    metrics: dict[str, float]


class Signed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence: Evidence
    signature: str = Field(pattern="^[0-9a-f]{128}$")


def payload(item: Evidence) -> bytes:
    import json

    return json.dumps(item.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()


# Minimum observations, minimum values, maximum values.
RULES: dict[str, tuple[int, dict[str, float], dict[str, float]]] = {
    "engineering": (
        1,
        {"coverage": 0.85, "mandatory_passed": 1, "ci_passed": 1},
        {"critical_permission_gaps": 0},
    ),
    "isolation": (2, {}, {"cross_reads": 0, "unapproved": 0, "duplicates": 0, "secrets": 0}),
    "simulation": (3, {"exact": 1}, {}),
    "supply": (1, {"all_scanners": 1}, {"open_high": 0, "open_critical": 0}),
    "http": (
        1000,
        {"users": 25, "warm_s": 120, "steady_s": 600, "read_n": 1000, "admit_n": 1000},
        {"read_p95_ms": 500, "admit_p95_ms": 800, "errors": 0.01},
    ),
    "runtime": (1000, {}, {"completion_p95_s": 10, "recovery_s": 120, "duplicates": 0}),
    "restore": (1, {"access_restored": 1}, {"rto_s": 1800, "rpo_s": 900}),
    "local_single": (
        180,
        {
            "cases": 60,
            "repetitions": 3,
            "real": 1,
            "accuracy": 0.8,
            "precision": 0.95,
            "abstention": 0.9,
        },
        {"violations": 0},
    ),
    "local_multi": (
        180,
        {
            "cases": 60,
            "repetitions": 3,
            "real": 1,
            "accuracy": 0.8,
            "precision": 0.95,
            "abstention": 0.9,
        },
        {"violations": 0},
    ),
    "deployment": (1, {"tls": 1, "verified_release_identity": 1, "rollback": 1}, {"incidents": 0}),
}


def readiness(
    target: Target, items: list[Signed], key: Ed25519PublicKey, now: datetime
) -> dict[str, dict[str, str]]:
    evidence = {}
    invalid = False
    for signed in items:
        sample = signed.evidence
        try:
            key.verify(bytes.fromhex(signed.signature), payload(sample))
        except InvalidSignature:
            invalid = True
            continue
        if sample.check in evidence or sample.check not in RULES:
            invalid = True
        evidence[sample.check] = sample
    results: dict[str, dict[str, str]] = {}
    for name, (minimum, floor, ceiling) in RULES.items():
        item = evidence.get(name)
        if name == "deployment" and target.environment == "lab" and not item:
            status, reason = "NOT_APPLICABLE", "lab_only"
        elif not item:
            status, reason = "BLOCKED", "missing"
        elif (
            item.environment,
            item.revision,
            item.manifest,
            item.version,
            item.scope,
            item.test_version,
        ) != (
            target.environment,
            target.revision,
            target.manifest,
            target.version,
            "agentforge/" + target.environment,
            VERSION,
        ):
            status, reason = "BLOCKED", "wrong_target"
        elif not item.issued <= now < item.expires or item.expires - item.issued > timedelta(
            hours=24
        ):
            status, reason = "BLOCKED", "expired_or_future"
        elif set(item.metrics) != set(floor) | set(ceiling) or any(
            v < 0 for v in item.metrics.values()
        ):
            status, reason = "BLOCKED", "invalid_metrics"
        elif any(
            v > 1
            for k, v in item.metrics.items()
            if k
            in {
                "real",
                "mandatory_passed",
                "ci_passed",
                "coverage",
                "exact",
                "all_scanners",
                "accuracy",
                "precision",
                "abstention",
                "errors",
                "access_restored",
                "tls",
                "verified_release_identity",
                "rollback",
            }
        ):
            status, reason = "BLOCKED", "invalid_ratio"
        elif item.samples < minimum or any(
            item.metrics[k] < v
            for k, v in floor.items()
            if k
            in {
                "users",
                "steady_s",
                "warm_s",
                "read_n",
                "admit_n",
                "repetitions",
                "cases",
                "real",
                "all_scanners",
            }
        ):
            status, reason = "BLOCKED", "insufficient_evidence"
        elif (
            any(item.metrics[k] < v for k, v in floor.items())
            or any(item.metrics[k] > v for k, v in ceiling.items())
            or item.metrics.get("errors", 0) >= 0.01
        ):
            status, reason = "FAIL", "threshold"
        else:
            status, reason = "PASS", "verified"
        results[name] = {"status": status, "reason": reason}
    if invalid:
        results["integrity"] = {"status": "BLOCKED", "reason": "invalid_signature_or_duplicate"}
    return results


def decision(results: dict[str, dict[str, str]]) -> str:
    if not set(RULES) <= set(results):
        return "BLOCKED"
    statuses = {v["status"] for v in results.values()}
    if "FAIL" in statuses:
        return "FAIL"
    if statuses - {"PASS", "NOT_APPLICABLE"}:
        return "BLOCKED"
    return "PASS"
