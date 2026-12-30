from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest

from packages.models.base import Request
from packages.models.deterministic import Deterministic
from packages.models.routing import Candidate, Policy, Router, RoutingError

ORG = uuid4()
POLICY = Policy(ORG, "review", "local", Decimal(2), "lab")
PRIMARY = Candidate(
    "one",
    Deterministic(clock=lambda: 1, fault="timeout"),
    "lab",
    frozenset({ORG}),
    frozenset({"review"}),
    frozenset({"local"}),
    frozenset({"json"}),
    0,
    1,
    Decimal(1),
)
BACKUP = replace(PRIMARY, name="two", priority=2, provider=Deterministic(clock=lambda: 1))
REQ = Request("review", "[]", "logical", 5)


def test_policy_and_breaker() -> None:
    wrong = replace(BACKUP, name="wrong", priority=1, remote=True)
    router = Router([BACKUP, wrong, PRIMARY], clock=lambda: 1)
    outcome = router.generate(POLICY, REQ)
    assert [a.reason for a in outcome.attempts] == ["timeout", "policy", "selected"]
    assert len({a.id for a in outcome.attempts}) == 3
    assert outcome.result.parsed and outcome.result.parsed["finding"] == "insufficient_evidence"
    assert router.generate(POLICY, REQ).attempts[0].reason == "circuit_open"


def test_fail_closed() -> None:
    router = Router([PRIMARY, BACKUP], clock=lambda: 1)
    with pytest.raises(RoutingError, match="policy"):
        router.generate(replace(POLICY, tenant=uuid4()), REQ)
    with pytest.raises(RoutingError, match="timeout"):
        router.generate(POLICY, replace(REQ, deadline=1))
    with pytest.raises(RoutingError, match="policy"):
        router.generate(replace(POLICY, profile="production"), REQ)
    with pytest.raises(RoutingError, match="timeout"):
        router.generate(replace(POLICY, ceiling=Decimal(1)), REQ)


@pytest.mark.parametrize("transient", [True, False])
def test_exhaustion(transient: bool) -> None:
    faulty = Deterministic(clock=lambda: 1, fault="unavailable" if transient else "invalid_json")
    router = Router(
        [replace(PRIMARY, provider=faulty), replace(BACKUP, provider=faulty)], clock=lambda: 1
    )
    with pytest.raises(RoutingError) as exc:
        router.generate(POLICY, REQ)
    assert len(exc.value.attempts) == (2 if transient else 1)
