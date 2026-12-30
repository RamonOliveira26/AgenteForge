"""Only fixed operation and outcome dimensions. No request, run or organization values."""

from os import getenv
from socket import gethostbyname
from typing import Literal

from prometheus_client import CollectorRegistry, Counter, Histogram, start_http_server

api_registry = CollectorRegistry()
worker_registry = CollectorRegistry()
buckets = (
    0.01,
    0.025,
    0.05,
    0.1,
    0.2,
    0.3,
    0.4,
    0.5,
    0.65,
    0.8,
    1,
    1.5,
    2,
    3,
    5,
    8,
    10,
    15,
    30,
    60,
    120,
    300,
)
latency = Histogram(
    "af_http_seconds",
    "HTTP response headers",
    ["operation", "outcome"],
    buckets=buckets,
    registry=api_registry,
)
blocked = Counter(
    "af_blocks", "Requests blocked by policy or quota", ["reason"], registry=api_registry
)
admitted = Counter(
    "af_admitted", "New runs, excluding retries of the same request", registry=api_registry
)
attempts = Counter(
    "af_attempts", "Worker attempts with an acquired lease", registry=worker_registry
)
execution = Histogram(
    "af_execution_seconds",
    "Active time by worker attempt",
    ["outcome"],
    buckets=buckets,
    registry=worker_registry,
)
provider = Histogram(
    "af_model_seconds",
    "Provider attempt time",
    ["outcome"],
    buckets=buckets,
    registry=worker_registry,
)


def request_time(method: str, path: str, status: int, seconds: float) -> None:
    if not path.startswith("/api/v1/"):
        return
    operation = (
        "admit"
        if method == "POST" and path == "/api/v1/runs"
        else "read"
        if method == "GET"
        else "write"
    )
    outcome = "server_error" if status >= 500 else "client_error" if status >= 400 else "ok"
    latency.labels(operation, outcome).observe(seconds)
    if status in {401, 403, 429}:
        blocked.labels("quota" if status == 429 else "permission").inc()


def serve(service: Literal["api", "worker"]) -> None:
    if getenv("AF_METRICS_SERVICE") != service:
        return
    registry = worker_registry if service == "worker" else api_registry
    if service == "worker":
        from packages.storage.measurements import Ledger

        registry.register(Ledger())
    start_http_server(9411, addr=getenv("AF_METRICS_POD_IP") or gethostbyname(service + "-metrics"), registry=registry)
