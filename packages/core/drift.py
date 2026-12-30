"""Only aggregate observations. No model, provider or publication mutation."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    start: datetime
    end: datetime
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    model: str = Field(pattern=r"^[a-zA-Z0-9:._-]{1,128}$")
    strategy: Literal["single", "multi"]
    environment: Literal["lab", "staging", "production"]
    n: int = Field(ge=0)
    supported: int = Field(ge=0)
    groups: dict[str, int]
    spend: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    labeled_version: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{1,64}$")
    labeled: int = Field(default=0, ge=0)
    correct: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if not self.start.tzinfo or not self.end.tzinfo or self.end <= self.start:
            raise ValueError("Absolute interval required")
        if self.supported > self.n or not 0 <= self.correct <= self.labeled <= self.n:
            raise ValueError("Invalid counts")
        if bool(self.labeled) != bool(self.labeled_version) or (self.spend is None) != (
            self.currency is None
        ):
            raise ValueError("Missing provenance")
        if (
            not set(self.groups) <= {"queue", "destination", "change", "other"}
            or any(v < 0 for v in self.groups.values())
            or sum(self.groups.values()) != self.n
        ):
            raise ValueError("Invalid incident histogram")
        return self


MIN = 30


def observations(ref: Window, new: Window) -> dict[str, bool]:
    if (ref.revision, ref.model, ref.strategy, ref.environment, ref.end - ref.start) != (
        new.revision,
        new.model,
        new.strategy,
        new.environment,
        new.end - new.start,
    ):
        raise ValueError("Incompatible windows")
    if ref.end > new.start:
        raise ValueError("Overlapping windows")
    if min(new.n, ref.n) < MIN:
        return {}
    diff = (
        sum(
            abs(new.groups.get(k, 0) / new.n - ref.groups.get(k, 0) / ref.n)
            for k in set(new.groups) | set(ref.groups)
        )
        / 2
    )
    checks = {
        "mix": diff >= 0.2,
        "support": ref.supported / ref.n - new.supported / new.n >= 0.1 - 1e-12,
    }
    if ref.spend is not None and new.spend is not None and ref.currency == new.currency:
        checks["spend"] = new.spend / new.n > ref.spend / ref.n * Decimal("1.20")
    if ref.labeled_version == new.labeled_version and min(ref.labeled, new.labeled) >= MIN:
        checks["labeled_accuracy"] = (
            ref.correct / ref.labeled - new.correct / new.labeled >= 0.1 - 1e-12
        )
    return checks


def examine(reference: Window, history: list[Window]) -> list[dict[str, str]]:
    opened: set[str] = set()
    pending: set[str] = set()
    records = []
    previous = None
    for row in history:
        if previous and row.start < previous:
            raise ValueError("Overlapping or reordered windows")
        if previous != row.start:
            pending.clear()
        checks = observations(reference, row)
        alarms = {k for k, v in checks.items() if v}
        for name in sorted(checks):
            state = None
            if name in alarms & pending and name not in opened:
                opened.add(name)
                state = "firing"
            elif name in opened and not checks[name]:
                opened.remove(name)
                state = "resolved"
            if state:
                records.append(
                    {
                        "indicator": name,
                        "state": state,
                        "end": row.end.isoformat(),
                        "evidence": "labeled" if name == "labeled_accuracy" else "observational",
                        "model": row.model,
                        "revision": row.revision,
                        "strategy": row.strategy,
                        "environment": row.environment,
                    }
                )
        pending = alarms
        previous = row.end
    return records
