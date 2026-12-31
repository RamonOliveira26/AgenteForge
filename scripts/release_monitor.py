"""One UTC sample per protected runner invocation. Persist before any recovery."""

import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from artifacts import verify
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from oci import digest, encode
from preflight import Configuration, load, preflight
from release_state import WINDOWS, Conflict, Data, Pending, due, incident, mutex
from tracking import atomic, utc

from deploy import smoke


def home(sha: str) -> Path:
    import re

    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid revision")
    root = Path(os.environ["AF_DURABLE_RECEIPTS"]).resolve(strict=True)
    if not root.is_absolute() or not root.is_dir() or root.is_relative_to(Path.cwd()):
        raise PermissionError("External restricted receipt volume required")
    return root / "monitor" / sha


def sample(cfg: Configuration, manifest: Data, now: datetime) -> Data:
    expected = digest(encode(manifest))
    if (
        cfg.fingerprint() != os.environ["AF_APPROVED_CONFIG_SHA256"]
        or expected != os.environ["AF_APPROVED_MANIFEST"]
    ):
        raise Conflict("Scope mismatch")
    with httpx.Client(trust_env=False, timeout=10, follow_redirects=False) as client:
        resp = client.get(cfg.operations.monitoring_url)
        resp.raise_for_status()
        row: Data = resp.json()
    if (
        row["cluster"] != cfg.production.cluster_uid
        or row["manifest"] != expected
        or row["revision"] != manifest["revision"]
        or row["environment"] != "production"
        or not timedelta(0) <= now - datetime.fromisoformat(row["at"]) < timedelta(minutes=2)
    ):
        raise Conflict("Untrusted monitor data")
    keys = (
        "isolation",
        "approval",
        "integrity",
        "cost",
        "telemetry",
        "effects",
        "version",
        "alerts",
        "available",
    )
    quantities = ("eligible_stalled_s", "period_s", "n", "server_errors", "read_ms", "admit_ms")
    if any(type(row[k]) is not bool for k in keys) or any(
        type(row[k]) not in (int, float) or not 0 <= row[k] < 10**12 for k in quantities
    ):
        raise ValueError("Invalid telemetry")
    if row["phase"] == "live":
        switched = datetime.fromisoformat(row["traffic_switched_at"])
        if switched > datetime.fromisoformat(row["at"]):
            raise Conflict("Traffic timestamp in the future")
        try:
            smoke(cfg.production, manifest)
        except (OSError, httpx.HTTPError):
            row["available"] = False
    elif row["phase"] not in {"armed", "candidate"}:
        raise Conflict("Unexpected stage")
    return {
        k: row[k]
        for k in (*keys, *quantities, "at", "phase", "manifest", "revision", "traffic_switched_at")
    }


def record(folder: Path, row: Data, now: datetime, job: str) -> Data:
    path = folder / "observations.json"
    previous: Data = (
        json.loads(path.read_bytes())
        if path.exists()
        else {
            "mode": "release",
            "manifest": row["manifest"],
            "revision": row["revision"],
            "windows": {},
            "samples": [],
            "status": "ARMED",
        }
    )
    if (
        row["manifest"] != previous["manifest"]
        or row["revision"] != previous["revision"]
        or previous["status"] == "INCIDENT_OPEN"
    ):
        raise Conflict("Incident or wrong observation identity")
    samples = previous["samples"]
    if samples and datetime.fromisoformat(samples[-1]["at"]) >= datetime.fromisoformat(row["at"]):
        raise Pending("Fresh telemetry required")
    if samples and now - datetime.fromisoformat(samples[-1]["checked"]) > timedelta(minutes=3):
        raise Conflict("Observer gap")
    samples.append({**row, "checked": now.isoformat(), "job": job})
    if incident(samples):
        previous["status"] = "INCIDENT_OPEN"
    elif row["phase"] == "live":
        stamp = previous.setdefault("traffic", row["traffic_switched_at"])
        if stamp != row["traffic_switched_at"]:
            raise Conflict("Traffic identity changed")
        seconds = due(
            datetime.fromisoformat(stamp), datetime.fromisoformat(row["at"]), previous["windows"]
        )
        if seconds is not None and row["available"]:
            previous["windows"][str(seconds)] = samples[-1]
        previous["status"] = "VERIFIED" if len(previous["windows"]) == len(WINDOWS) else "OBSERVING"
    elif "traffic" in previous:
        raise Conflict("Lost live signal")
    atomic(path, previous)
    return previous


def main() -> int:
    cfg = load()
    if (
        preflight("production")["status"] != "PASS"
        or os.environ.get("AF_ENVIRONMENT") != "production"
    ):
        raise PermissionError("No approved observer")
    envelope = json.loads(
        (Path(os.environ["AF_RELEASE_DIR"]) / "release-manifest.json").read_bytes()
    )
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(os.environ["AF_BUILDER_TRUST"]))
    manifest = verify(
        envelope,
        key,
        os.environ["AF_BUILDER_ID"],
        os.environ["AF_TRUSTED_REVISION"],
        cfg.registry,
        lab=False,
    )
    if digest(encode(manifest)) != os.environ["AF_APPROVED_MANIFEST"]:
        raise Conflict("No trusted manifest")
    root = home(manifest["revision"])
    job = os.environ["AF_MONITOR_JOB_URL"]
    if not job.startswith("https://") or not cfg.operations.alert_receiver_ref:
        raise PermissionError("Missing monitor identity")
    with mutex(root):
        try:
            now = datetime.now(UTC)
            state = record(root, sample(cfg, manifest, now), now, job)
            if state["status"] == "INCIDENT_OPEN":
                raise Conflict("Critical observation")
        except Pending:
            return 3
        except (OSError, ValueError, TypeError, KeyError, Conflict, httpx.HTTPError):
            atomic(
                root / "incident.json",
                {
                    "at": utc(),
                    "status": "INCIDENT_OPEN",
                    "job": job,
                    "manifest": digest(encode(manifest)),
                    "receiver": cfg.operations.alert_receiver_ref,
                },
            )
            if os.getenv("AF_ROLLBACK_APPROVAL") == digest(encode(manifest)):
                from rollback import rollback

                rollback("production", "1.0.0")
            return 1
        print(
            json.dumps(
                {"status": state["status"], "at": utc(), "observations": len(state["windows"])}
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
