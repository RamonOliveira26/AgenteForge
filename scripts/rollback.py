"""Stop new traffic before draining workers. Never write to the database or queue."""

import argparse
import json
import os
import re
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from kube_lab import execute
from oci import digest, encode
from preflight import Target
from promotion import SIDES, Command, active, exclusive, switch, workers
from rollout_lab import references
from tracking import atomic, lock

from deploy import authorized, receipt_path, smoke

MAINTENANCE = "maintenance"


def compatible(observed: str, supported: list[str]) -> None:
    if (
        not isinstance(supported, list)
        or not re.fullmatch(r"[0-9]{4}", observed)
        or observed not in supported
    ):
        raise PermissionError("Unverified database compatibility")


def validate_observation(
    state: dict[str, str], plan: dict[str, Any], side: str, now: datetime
) -> None:
    if (
        state["manifest"] != plan["manifest"]
        or state["schema"] != plan["schema"]
        or state["side"] != side
        or not timedelta(0) <= now - datetime.fromisoformat(state["at"]) < timedelta(minutes=2)
    ):
        raise PermissionError("Recovery state is stale or inconsistent")


def verify_side(k: Command, name: str, images: dict[str, str]) -> None:
    if name not in SIDES:
        raise ValueError("Unknown workload")
    for component in ("api", "web", "worker"):
        ref = images[component]
        if not re.fullmatch(r"[^\s@]+@sha256:[a-f0-9]{64}", ref):
            raise ValueError("Expected digest")
        containers = json.loads(k("get", "deployment", name + "-" + component, "-o", "json"))[
            "spec"
        ]["template"]["spec"]["containers"]
        if len(containers) != 1 or containers[0]["image"] != ref:
            raise PermissionError("Unexpected workload digest")


def reverse(
    k: Command,
    host: str,
    plan: dict[str, Any],
    receipt: Path,
    check: Callable[[str], None],
    *,
    observe: Callable[[str], object] | None = None,
) -> None:
    bad = plan["candidate"]
    old = plan["prior"]
    count = plan["prior_workers"]
    if (
        bad not in SIDES
        or old not in SIDES | {MAINTENANCE}
        or old == bad
        or type(count) is not int
        or not (count == 0 if old == MAINTENANCE else 1 <= count <= 20)
    ):
        raise PermissionError("Invalid recovery plan")
    compatible(plan["schema"], plan["supported"])
    key = digest(encode(plan))
    with exclusive(k):
        side, version = active(k, host)
        if observe is not None:
            observe(side)
        data = {
            "status": "STARTED",
            "id": key,
            "at": datetime.now(UTC).isoformat(),
            "prior": old,
            "candidate": bad,
        }
        if receipt.exists():
            data = json.loads(receipt.read_bytes())
            if data["id"] != key:
                raise PermissionError("Different recovery in progress")
            if data["status"] == "ROLLED_BACK":
                if side != old:
                    raise PermissionError("Route drift")
                check(old)
                return
        elif side != bad:
            raise PermissionError("Unconfirmed incident")
        verify_side(k, bad, plan["images"])
        if old != MAINTENANCE:
            verify_side(k, old, plan["stable_images"])
        atomic(receipt, data)
        if side == bad:
            switch(k, host, bad, MAINTENANCE, version)
        elif side not in (MAINTENANCE, old):
            raise RuntimeError("Route changed during recovery")
        if active(k, host)[0] == MAINTENANCE:
            check(MAINTENANCE)
            data.update(status="PAUSED")
            atomic(receipt, data)
            workers(k, bad, 0)
            for role in ("api", "web"):
                k("scale", "deployment/" + bad + "-" + role, "--replicas=0")
            data.update(status="DRAINED")
            atomic(receipt, data)
            if old != MAINTENANCE:
                for role in ("web", "api"):
                    k("rollout", "status", "deployment/" + old + "-" + role, "--timeout=180s")
                workers(k, old, count)
                switch(k, host, MAINTENANCE, old, active(k, host)[1])
        if active(k, host)[0] != old:
            raise RuntimeError("Rollback route mismatch")
        check(old)
        data.update(status="ROLLED_BACK", ended_at=datetime.now(UTC).isoformat())
        atomic(receipt, data)


def rollback(target: Target, version: str) -> None:
    d, m, _ = authorized(target, Path(os.environ["AF_RELEASE_DIR"]) / "release-manifest.json")
    host = urlsplit(d.url).hostname
    if (
        not host
        or m["version"] != version
        or os.getenv("AF_ROLLBACK_APPROVAL") != digest(encode(m))
    ):
        raise PermissionError("Incident recovery not approved")

    def k(*args: str) -> str:
        return execute("kubectl", "--context", d.context, "-n", d.namespace, *args)

    plan = json.loads(k("get", "configmap", "agentforge-recovery", "-o", "json"))["data"][
        "plan.json"
    ]
    if digest(plan.encode()) != os.getenv("AF_APPROVED_RECOVERY"):
        raise PermissionError("Missing platform approval")
    p = json.loads(plan)
    file = receipt_path(target, m)
    prior = json.loads(file.read_bytes())
    if (
        p["target"] != target
        or p["cluster"] != d.cluster_uid
        or p["namespace"] != d.namespace
        or p["images"] != references(m)
        or p["manifest"] != digest(encode(m))
        or prior["manifest"] != p["manifest"]
        or prior["target"] != target
        or prior["namespace"] != d.namespace
        or prior["revision"] != m["revision"]
        or (p["prior"] != MAINTENANCE and references(p["stable"]) != p["stable_images"])
        or any(prior[field] != p[field] for field in ("prior", "prior_workers", "candidate"))
    ):
        raise PermissionError("Unexpected recovery identity")

    def observation(side: str) -> dict[str, str]:
        state: dict[str, str] = json.loads(
            k("get", "configmap", "agentforge-recovery-state", "-o", "json")
        )["data"]
        validate_observation(state, p, side, datetime.now(UTC))
        return state

    def verify(side: str) -> None:
        if side == MAINTENANCE:
            response = httpx.get(d.url + "/version", timeout=10, trust_env=False)
            if (
                response.status_code != 503
                or response.headers.get("X-AgentForge-State") != "maintenance"
            ):
                raise RuntimeError("Maintenance not active")
        else:
            smoke(d, p["stable"])
            verify_side(k, side, p["stable_images"])
        state = observation(side)
        if any(state[x] != "PASS" for x in ("jobs", "approvals", "effects", "access")):
            raise RuntimeError("Recovery evidence pending")

    reverse(k, host, p, file.with_suffix(".rollback.json"), verify, observe=observation)
    prior.update(status="ROLLED_BACK", current=p["prior"])
    atomic(file, prior)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["staging", "production"], required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    try:
        with lock():
            rollback(args.target, args.version)
    except (
        KeyError,
        ValueError,
        TypeError,
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
        httpx.HTTPError,
    ):
        print(json.dumps({"status": "INCIDENT_OPEN", "target": args.target}))
        raise SystemExit(2)
    print(json.dumps({"status": "ROLLED_BACK", "target": args.target}))
