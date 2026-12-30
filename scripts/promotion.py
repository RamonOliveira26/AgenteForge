"""Compare-and-swap ingress route and one worker pool at a time."""

import json
import os
import secrets
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from kube_lab import execute
from oci import digest, encode
from preflight import Target
from tracking import atomic

from deploy import authorized, job, receipt_path, rollout, settings, smoke

Command = Callable[..., str]
SIDES = {"forge-blue", "forge-green"}
ROUTE = "forge-live"
GATE = "forge-deployment-lock"


def approved(manifest: dict[str, Any]) -> None:
    expected = digest(encode(manifest))
    if (
        os.getenv("AF_ENVIRONMENT") != "production"
        or os.getenv("AF_PRODUCTION_APPROVAL") != expected
        or os.getenv("AF_VERIFIED_STAGING_MANIFEST") != expected
        or os.getenv("AF_MONITOR_ARMED") != expected
    ):
        raise PermissionError("Approval, staging proof and monitor required")


@contextmanager
def exclusive(k: Command) -> Iterator[None]:
    owner = secrets.token_hex(24)
    raw = k("get", "configmap", GATE, "--ignore-not-found", "-o", "json")
    if raw:
        existing = json.loads(raw)
        if existing["data"].get("holder"):
            raise PermissionError("Operation in progress")
        patch = [
            {
                "op": "test",
                "path": "/metadata/resourceVersion",
                "value": existing["metadata"]["resourceVersion"],
            },
            {"op": "replace", "path": "/data/holder", "value": owner},
        ]
        k("patch", "configmap", GATE, "--type=json", "-p", json.dumps(patch))
    else:
        k("create", "configmap", GATE, "--from-literal=holder=" + owner)
    try:
        yield
    finally:
        k(
            "patch",
            "configmap",
            GATE,
            "--type=json",
            "-p",
            json.dumps(
                [
                    {"op": "test", "path": "/data/holder", "value": owner},
                    {"op": "replace", "path": "/data/holder", "value": ""},
                ]
            ),
        )


def active(k: Command, domain: str) -> tuple[str, str]:
    ingress = json.loads(k("get", "ingress", ROUTE, "-o", "json"))
    (rule,) = ingress["spec"]["rules"]
    paths = rule["http"]["paths"]
    current = paths[0]["backend"]["service"]["name"].removesuffix("-api")
    if (
        rule["host"] != domain
        or current not in SIDES | {"maintenance"}
        or [(item["path"], item["backend"]["service"]["name"]) for item in paths]
        != [("/api", current + "-api"), ("/", current + "-web")]
    ):
        raise PermissionError("Unexpected route")
    return current, ingress["metadata"]["resourceVersion"]


def switch(k: Command, domain: str, current: str, destination: str, version: str) -> None:
    if destination not in SIDES | {"maintenance"} or active(k, domain) != (current, version):
        raise PermissionError("Route changed")
    patch = [{"op": "test", "path": "/metadata/resourceVersion", "value": version}]
    for i, kind in enumerate(("api", "web")):
        prefix = f"/spec/rules/0/http/paths/{i}/backend/service/name"
        patch.extend(
            [
                {"op": "test", "path": prefix, "value": current + "-" + kind},
                {"op": "replace", "path": prefix, "value": destination + "-" + kind},
            ]
        )
    k("patch", "ingress", ROUTE, "--type=json", "-p", json.dumps(patch))
    if active(k, domain)[0] != destination:
        raise RuntimeError("Switch not confirmed")


def workers(k: Command, release: str, count: int) -> None:
    if release == "maintenance":
        return
    if release not in SIDES or not 0 <= count <= 20:
        raise ValueError("Invalid scale")
    k("scale", "deployment/" + release + "-worker", "--replicas=" + str(count))
    if count:
        k("rollout", "status", "deployment/" + release + "-worker", "--timeout=200s")
    else:
        selector = "app.kubernetes.io/instance=" + release + ",app.kubernetes.io/component=worker"
        if k("get", "pod", "-l", selector, "-o", "name"):
            k("wait", "--for=delete", "pod", "-l", selector, "--timeout=200s")
        if k("get", "pod", "-l", selector, "-o", "name"):
            raise RuntimeError("Worker drain incomplete")


def cutover(
    k: Command, host: str, before: tuple[str, str], green: str, old_count: int, count: int
) -> None:
    old, version = before
    if old == green or green not in SIDES or count < 1 or active(k, host) != before:
        raise PermissionError("Unsafe promotion")
    workers(k, old, 0)
    try:
        workers(k, green, count)
        switch(k, host, old, green, version)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        current, _ = active(k, host)
        if current == old:
            workers(k, green, 0)
            workers(k, old, old_count)
        raise


def candidate_window(report: dict[str, str], side: str, started: datetime, now: datetime) -> None:
    """Require time-separated successes from the isolated candidate, including both ends."""
    if (
        report.get("side") != side
        or side not in SIDES
        or report.get("traffic") != "synthetic-only"
        or any(
            report.get(check) != "PASS"
            for check in (
                "tls",
                "identity",
                "persistence",
                "queue",
                "version",
                "health",
                "cost",
                "metrics",
            )
        )
    ):
        raise PermissionError("Missing independent candidate checks")
    end = datetime.fromisoformat(report["at"])
    if not started <= end <= now or now - end > timedelta(minutes=2):
        raise PermissionError("Stale candidate observations")
    groups = {}
    for key, count in (("probes", 30), ("journeys", 3)):
        rows = json.loads(report[key])
        if not isinstance(rows, list) or not count <= len(rows) <= 2000:
            raise PermissionError("Insufficient observations")
        times: list[datetime] = []
        for row in rows:
            t = datetime.fromisoformat(row["at"])
            if row["status"] != "PASS" or not started <= t <= end or (times and t <= times[-1]):
                raise PermissionError("Invalid or unsuccessful sample")
            times.append(t)
        groups[key] = times
    p = groups["probes"]
    if (
        p[-1] - p[0] < timedelta(minutes=15)
        or end - p[-1] > timedelta(seconds=60)
        or any(b - a > timedelta(seconds=60) for a, b in pairwise(p))
        or not all(p[0] <= t <= p[-1] for t in groups["journeys"])
    ):
        raise PermissionError("Incomplete candidate window")


def promote(path: Path, target: Target = "production") -> None:
    d, manifest, chart = authorized(target, path)
    if target == "production":
        approved(manifest)
    host = urlsplit(d.url).hostname
    if not host:
        raise ValueError("Missing approved host")

    def k(*args: str) -> str:
        return execute("kubectl", "--context", d.context, "-n", d.namespace, *args)

    with exclusive(k):
        before = active(k, host)
        blue = before[0]
        green = "forge-green" if blue == "forge-blue" else "forge-blue"
        receipt = receipt_path(target, manifest)
        if receipt.exists():
            saved = json.loads(receipt.read_bytes())
            if saved["status"] == "ACTIVE" and saved["current"] == blue:
                smoke(d, manifest)
                return
            raise PermissionError("Reconciliation required")
        old_count = (
            0
            if blue == "maintenance"
            else int(k("get", "deployment/" + blue + "-worker", "-o", "jsonpath={.spec.replicas}"))
        )
        values = settings(target, d, manifest, 0)
        values["edge"]["publish"] = False
        record = rollout(target, d, chart, manifest, green, values)
        record.update(prior=blue, prior_workers=old_count, candidate=green, status="ISOLATED")
        atomic(receipt, record)
        began = datetime.now(UTC)
        proof = job(d, "agentforge-acceptance", "af-accept-", manifest)
        if target == "production":
            data = json.loads(
                k("get", "configmap", "af-accept-" + manifest["revision"][:12], "-o", "json")
            )["data"]
            if digest(encode(data)) != proof:
                raise PermissionError("Acceptance report changed")
            candidate_window(data, green, began, datetime.now(UTC))
            approved(manifest)
        cutover(k, host, before, green, old_count, 1)
        record.update(status="TRAFFIC", current=green, acceptance=proof)
        atomic(receipt, record)
        smoke(d, manifest)
        record["status"] = "ACTIVE"
        atomic(receipt, record)
