from datetime import UTC, datetime, timedelta

import pytest

from packages.core.limits import Limits, Transition, decide


def test_deadlines() -> None:
    now = datetime.now(UTC)
    budget = Limits(now + timedelta(minutes=3))
    assert budget.remaining(now) == 120
    assert decide(budget, now, "capacity", 1, lambda: 0) == Transition(
        "retry_wait", now + timedelta(seconds=1)
    )
    assert decide(budget, now, "timeout", 2, lambda: 1) == Transition(
        "retry_wait", now + timedelta(seconds=2.5)
    )
    assert decide(budget, now, "timeout", 3) == Transition("failed")
    assert decide(budget, now, "policy", 1) == Transition("failed")
    assert decide(budget, now, "cancelled", 1) == Transition("cancelled")
    assert decide(budget, budget.deadline, "unavailable", 1) == Transition("expired")
    assert decide(budget, budget.deadline - timedelta(milliseconds=50), "timeout", 1) == Transition(
        "expired"
    )
    with pytest.raises(ValueError):
        Limits(now, calls=0)
