"""Private volatile sink. No relay, raw alert labels or templated text stored."""

from collections import deque
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, openapi_url=None)
actions = {
    "QueueStalled": [
        "worker",
        "Check worker leases and Redis health before restarting an idempotent consumer.",
    ],
    "HttpBudget": ["api", "Inspect recent changes and roll back the faulty deployment."],
    "ProviderDown": [
        "worker",
        "Check provider readiness and circuit state. Keep paid fallback disabled.",
    ],
    "TokenBudget": ["worker", "Review quotas and measured tokens. Pause admission if necessary."],
    "TelemetryUnavailable": [
        "telemetry",
        "Inspect the private scrape network and exporter process.",
    ],
    "BackupFailed": [
        "storage",
        "Check backup job and storage. Perform an isolated recovery and block promotion.",
    ],
}
events: deque[dict[str, str]] = deque(maxlen=100)


class Item(BaseModel):
    status: Literal["firing", "resolved"]
    labels: dict[str, str]
    annotations: dict[str, str]


class Group(BaseModel):
    alerts: list[Item] = Field(max_length=100)


@app.post("/notify")
def accept(batch: Group) -> dict[str, bool]:
    for item in batch.alerts:
        name = item.labels.get("alertname", "")
        if name not in actions:
            continue
        service, action = actions[name]
        if item.labels.get("service") == service and item.annotations.get("action") == action:
            events.append(
                {"name": name, "service": service, "action": action, "state": item.status}
            )
    return {"accepted": True}


@app.get("/events")
def recent() -> list[dict[str, str]]:
    return list(events)
