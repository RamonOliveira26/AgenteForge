"""Observable rules for the deterministic lab provider."""
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import AwareDatetime, BaseModel


class Source(BaseModel):
    id: str
    time: AwareDatetime
    kind: str
    value: str | int | list[int]


class Report(BaseModel):
    mode: Literal["simulation"] = "simulation"
    finding: Literal["schema_mismatch", "insufficient_evidence", "transient_destination"]
    citations: list[str]


class Investigator(Protocol):
    def investigate(self, sources: Sequence[Source]) -> Report: ...


class Rules:
    def investigate(self, sources: Sequence[Source]) -> Report:
        ordered = sorted(sources, key=lambda source: source.time)
        for event in ordered:
            if event.kind == "schema_changed":
                rejected = next((s for s in ordered if s.kind == "consumer_rejected"
                                 and s.time > event.time and s.value == event.value), None)
                if rejected is None:
                    continue
                for metric in ordered:
                    if (metric.kind == "queue_depth" and metric.time > rejected.time
                            and isinstance(metric.value, list) and len(metric.value) >= 3
                            and all(a < b for a, b in zip(metric.value, metric.value[1:], strict=False))):
                        return Report(finding="schema_mismatch",
                                      citations=[event.id, rejected.id, metric.id])
            elif event.kind == "sink_unavailable":
                for recovered in ordered:
                    if recovered.kind == "sink_recovered" and recovered.time > event.time:
                        return Report(finding="transient_destination",
                                      citations=[event.id, recovered.id])
        return Report(finding="insufficient_evidence", citations=[])
