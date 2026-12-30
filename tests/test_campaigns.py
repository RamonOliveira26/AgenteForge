from datetime import UTC, datetime

import pytest

from apps.api.campaigns import cell, encode
from packages.core.campaigns import Arm, Campaign, regression


def suite() -> Campaign:
    agent = Arm(
        strategy="single",
        count=180,
        accuracy=0.87,
        precision=1,
        coverage=0.97,
        abstention=0.96,
        violations=0,
        p50_s=1,
        p95_s=4,
        tokens=30700,
        cost_per_resolution=None,
        currency=None,
        timeouts=0,
        invalid=0,
        missing=0,
    )
    return Campaign(
        dataset="a" * 64,
        version="sample",
        evidence="d" * 64,
        revision="4" * 64,
        mode="local",
        digest="5" * 64,
        model="small",
        updated=datetime.now(UTC),
        completed=True,
        arms=[agent, agent.model_copy(update={"strategy": "multi"})],
    )


def test_regression_and_block() -> None:
    first = suite()
    second = suite()
    assert first.eligible() and regression(first, second) == "tie"
    second.arms[0].accuracy = 0.94
    assert regression(first, second) == "improved"
    second.arms[1].precision = 0.90
    assert not second.eligible() and regression(first, second) == "regression"
    second.completed = False
    assert regression(first, second) == "incomplete"
    second.dataset = "b" * 64
    with pytest.raises(ValueError):
        regression(first, second)
    first.arms[1].violations = 1
    assert not first.eligible()
    second = suite()
    second.mode = "simulation"
    assert not second.eligible()


def test_formats_and_spreadsheet() -> None:
    report = suite()
    for text in ("=2+3", "   +1", "-1", "@name", "\tx", "\rx"):
        assert cell(text).startswith("'")
    assert Campaign.model_validate_json(encode(report, "json")) == report
    for ext in ("csv", "md", "json"):
        output = encode(report, ext)
        assert "single" in output and "multi" in output
        assert "required" not in output and "sources" not in output
