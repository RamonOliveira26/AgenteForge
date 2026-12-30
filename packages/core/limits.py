"""Server-owned execution limits and retry timing. Use UTC for scheduling."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from random import random
from typing import Literal

from packages.models.base import Kind
from packages.models.routing import TRANSIENT


@dataclass(frozen=True)
class Limits:
    deadline: datetime
    hops: int = 32
    token_limit: int = 32768
    calls: int = 8
    retries: int = 2
    timeout: float = 120

    def __post_init__(self) -> None:
        if (
            self.deadline.tzinfo is None
            or min(self.hops, self.token_limit, self.calls, self.timeout) <= 0
            or self.retries < 0
        ):
            raise ValueError("Invalid execution limits")

    def remaining(self, now: datetime) -> float:
        return min(self.timeout, max(0.0, (self.deadline - now).total_seconds()))


@dataclass(frozen=True)
class Transition:
    state: Literal["retry_wait", "failed", "cancelled", "expired"]
    wake: datetime | None = None


def decide(
    limits: Limits, now: datetime, failure: Kind, attempt: int, jitter: Callable[[], float] = random
) -> Transition:
    if failure == "cancelled":
        return Transition("cancelled")
    if limits.remaining(now) == 0:
        return Transition("expired")
    if failure not in TRANSIENT or attempt > limits.retries or attempt >= limits.calls:
        return Transition("failed")
    delay = min(30, 2 ** min(5, attempt - 1)) * (1 + 0.25 * jitter())
    wake = now + timedelta(seconds=delay)
    if wake >= limits.deadline:
        return Transition("expired")
    return Transition("retry_wait", wake)
