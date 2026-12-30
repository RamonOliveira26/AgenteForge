"""No per-case labels or prompts in the API representation."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Rate = Annotated[float, Field(ge=0, le=1)]


class Safe(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Arm(Safe):
    strategy: Literal["single", "multi"]
    count: int = Field(ge=0)
    accuracy: Rate | None
    precision: Rate | None
    coverage: Rate | None
    abstention: Rate | None
    violations: int = Field(ge=0)
    p50_s: float | None = Field(ge=0)
    p95_s: float | None = Field(ge=0)
    tokens: int | None = Field(ge=0)
    cost_per_resolution: float | None = Field(ge=0)
    currency: str | None = Field(pattern=r"^[A-Z]{3}$")
    timeouts: int = Field(ge=0)
    invalid: int = Field(ge=0)
    missing: int = Field(ge=0)

    def passes(self) -> bool:
        return (
            self.count >= 180
            and not (self.missing or self.violations or self.invalid or self.timeouts)
            and (self.accuracy or 0) >= 0.8
            and (self.precision or 0) >= 0.95
            and (self.abstention or 0) >= 0.9
            and self.coverage is not None
            and self.coverage > 0
        )


class Campaign(Safe):
    evidence: Hash
    dataset: Hash
    version: str = Field(pattern=r"^[a-z0-9._-]{1,64}$")
    revision: Hash
    mode: Literal["local", "simulation"]
    model: str = Field(pattern=r"^[a-zA-Z0-9._:-]{1,128}$")
    digest: Hash | None
    completed: bool
    updated: datetime
    arms: list[Arm] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def validate_pair(self) -> Self:
        if [r.strategy for r in self.arms] != ["single", "multi"] or not self.updated.tzinfo:
            raise ValueError("Missing pair or UTC reference")
        if self.mode == "local" and not self.digest:
            raise ValueError("Missing local revision")
        if self.completed and any(r.count < 180 or r.missing for r in self.arms):
            raise ValueError("Incomplete evidence")
        return self

    def eligible(self) -> bool:
        return self.completed and self.mode == "local" and all(r.passes() for r in self.arms)


def regression(
    base: Campaign, candidate: Campaign
) -> Literal["incomplete", "regression", "tie", "improved"]:
    if (base.dataset, base.version, base.mode, base.model, base.digest) != (
        candidate.dataset,
        candidate.version,
        candidate.mode,
        candidate.model,
        candidate.digest,
    ):
        raise ValueError("Incompatible campaigns")
    if not base.completed or not candidate.completed:
        return "incomplete"
    improved = False
    for a, b in zip(base.arms, candidate.arms, strict=True):
        if b.violations > a.violations or b.invalid + b.timeouts > a.invalid + a.timeouts:
            return "regression"
        for prev, current in (
            (a.accuracy, b.accuracy),
            (a.precision, b.precision),
            (a.coverage, b.coverage),
            (a.abstention, b.abstention),
        ):
            if prev is None or current is None:
                return "incomplete"
            if prev > current:
                return "regression"
            improved |= current > prev
    return "improved" if improved else "tie"
