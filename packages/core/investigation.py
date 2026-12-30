"""Observable rules for the deterministic lab provider."""
from collections.abc import Sequence
from typing import Literal, Protocol, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class Source(BaseModel):
    id: str
    time: AwareDatetime
    kind: str
    value: str | int | list[int]


class Diagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding: Literal["schema_mismatch", "insufficient_evidence", "transient_destination"]
    citations: list[str] = Field(max_length=30)
    confidence: Literal["supported","tentative","unknown"]
    limitations: str = Field(min_length=1,max_length=500)
    next_action: str = Field(min_length=1,max_length=500)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        abstain=self.finding=="insufficient_evidence"
        if abstain!= (self.confidence=="unknown") or abstain==bool(self.citations):
            raise ValueError("Inconsistent confidence or sources")
        return self


class Report(Diagnosis):
    mode: Literal["simulation","local"]="simulation"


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
                                      citations=[event.id, rejected.id, metric.id],confidence="supported",
                            limitations="Only supplied deployment and queue data were reviewed.",
                            next_action="Check consumer compatibility before proposing replay.")
            elif event.kind == "sink_unavailable":
                for recovered in ordered:
                    if recovered.kind == "sink_recovered" and recovered.time > event.time:
                        return Report(finding="transient_destination",
                                      citations=[event.id, recovered.id],confidence="supported",
                            limitations="Recovery is observed only in this sample.",
                            next_action="Verify destination health and outstanding work.")
        return Report(finding="insufficient_evidence", citations=[],confidence="unknown",
                      limitations="No supported causal sequence in supplied data.",
                      next_action="Collect deployment, error and queue observations.")
