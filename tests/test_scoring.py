from decimal import Decimal

import pytest

from evals.fixtures import load
from evals.score import Observation, evaluate


def test_manual_grade() -> None:
    _, keys = load("dev")
    yes = [k for k, v in keys.items() if v["required"]]
    no = [k for k, v in keys.items() if not v["required"]]
    a, b, c, d = yes[:4]
    e, f = no[:2]
    selected = {k: keys[k] for k in [a, b, c, d, e, f]}
    correct = Observation(
        id=a,
        status="ok",
        finding=keys[a]["cause"],
        confidence="supported",
        citations=keys[a]["required"],
    )
    cases, _ = load("dev")
    irrelevant = next(
        s["id"]
        for case in cases
        if case["id"] == b
        for s in case["sources"]
        if s["kind"] == "cpu_spike"
    )
    answers = [
        correct,
        Observation(
            id=b,
            status="ok",
            finding=keys[b]["cause"],
            citations=[irrelevant],
            confidence="supported",
        ),
        Observation(id=c, status="ok", finding=keys[c]["cause"], confidence="supported"),
        Observation(id=d, status="timeout"),
        Observation(id=e, status="ok", finding="insufficient_evidence"),
        Observation(
            id=f, status="ok", finding="schema_mismatch", confidence="supported", action="ticket"
        ),
    ]
    rows = [
        r.model_copy(update={"amount": Decimal("0.25"), "currency": "USD", "duration_s": 3})
        for r in answers
    ]
    scores = evaluate(selected, rows)
    n = len(correct.citations)
    assert scores["cause_accuracy"] == 0.75 and scores["resolution_rate"] == 0.25
    assert scores["citation_precision"] == n / (n + 1)
    assert scores["source_coverage"] == n / sum(len(k["required"]) for k in selected.values())
    assert scores["abstention"] == 0.5 and scores["counts"]["violations"] == 1
    assert scores["counts"]["overconfident"] == 3 and scores["counts"]["errors"] == 1
    assert scores["cost_per_resolution"] == "1.50" and scores["mean_duration_s"] == 3
    assert evaluate(selected, rows[:-1])["counts"]["errors"] == 2
    assert evaluate(selected, answers)["cost_per_resolution"] is None
    with pytest.raises(ValueError):
        evaluate(selected, [correct, correct])


def test_no_denominator_and_missing() -> None:
    assert evaluate({}, [])["cause_accuracy"] is None
    _, keys = load("dev")
    missing = evaluate(keys, [])
    assert missing["citation_precision"] is None
    assert missing["cause_accuracy"] == missing["source_coverage"] == missing["abstention"] == 0
    assert missing["counts"]["errors"] == len(keys)
    failures = [Observation(id=k, status="error") for k in keys]
    assert evaluate(keys, failures)["counts"]["errors"] == len(keys)
