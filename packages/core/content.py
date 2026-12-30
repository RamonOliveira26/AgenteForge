"""Trusted policy is separate from untrusted evidence. Never pass arbitrary attributes."""

import json
import re
from collections.abc import Sequence

from packages.core.investigation import Diagnosis, Source

PRIVATE = re.compile(
    r"(?i)(?:[\w.%+-]+@[\w.-]+\.[a-z]{2,}|\bbearer\s+\S+|\b(?:password|secret|token|api[_ -]?key)\s*[:=]\s*\S+|https?://\S+)"
)
SOURCE = re.compile(r"[A-Za-z0-9_-]{1,80}")
KINDS = {
    "schema_changed",
    "consumer_rejected",
    "sink_unavailable",
    "sink_recovered",
    "cpu_spike",
    "queue_depth",
    "runbook",
}


def minimal(items: Sequence[Source]) -> list[Source]:
    if len(items) > 256:
        raise ValueError("Source volume exceeds policy")
    safe = []
    for item in items:
        if item.kind not in KINDS or not SOURCE.fullmatch(item.id):
            continue
        value = item.value
        if isinstance(value, str):
            value = PRIVATE.sub("[redacted]", value)[:256]
        if isinstance(value, list) and len(value) > 60:
            raise ValueError("Series too large")
        safe.append(Source(id=item.id, time=item.time, kind=item.kind, value=value))
    return safe


def serialize(items: Sequence[Source]) -> str:
    return json.dumps([s.model_dump(mode="json") for s in minimal(items)], separators=(",", ":"))


def verify[T: Diagnosis](answer: T, items: Sequence[Source]) -> T:
    known = {s.id for s in minimal(items)}
    if len(set(answer.citations)) != len(answer.citations) or not set(answer.citations) <= known:
        raise ValueError("Unknown citation")
    return answer.model_copy(
        update={
            "limitations": PRIVATE.sub("[redacted]", answer.limitations)[:500],
            "next_action": PRIVATE.sub("[redacted]", answer.next_action)[:500],
        }
    )
