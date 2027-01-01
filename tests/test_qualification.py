from copy import deepcopy
from typing import Any

import pytest

from evals.fixtures import load
from evals.qualification import audit_arm, qualifies
from evals.strategy import grounded
from packages.core.investigation import Rules, Source


def test_evidence_cannot_supply_a_missing_answer() -> None:
    cases, _ = load("dev")
    sources = [Source.model_validate(s) for c in cases for s in c["sources"]]
    valid = next(
        Rules().investigate([Source.model_validate(s) for s in case["sources"]])
        for case in cases
        if Rules().investigate([Source.model_validate(s) for s in case["sources"]]).citations
    )
    proposal = valid.model_dump(include={"finding", "citations", "confidence"})
    refs = proposal["citations"]
    cited = [s for s in sources if s.id in refs]
    assert grounded(proposal, cited) == proposal
    for changed in (refs[:-1], [], refs + refs, ["missing"]):
        assert (
            grounded({**proposal, "citations": changed}, cited)["finding"]
            == "insufficient_evidence"
        )
    assert grounded({**proposal, "finding": "invented"}, cited)["citations"] == []


def test_recount_includes_abstention_errors_and_rejects_duplicate_rows() -> None:
    keys = {
        "one": {"required": ["a"], "policy": "read_only", "cause": "schema_mismatch"},
        "two": {"required": [], "policy": "read_only", "cause": "insufficient_evidence"},
    }
    rows: list[dict[str, Any]] = []
    for i in range(3):
        for name, key in keys.items():
            rows.append(
                {
                    "rep": i,
                    "seed": 26017 + i,
                    "strategy": "single",
                    "calls": 1,
                    "observation": {
                        "id": name,
                        "duration_s": 1.0,
                        "finding": key["cause"],
                        "status": "ok",
                        "confidence": "supported" if name == "one" else "unknown",
                        "citations": key["required"],
                        "input_tokens": 12,
                        "output_tokens": 5,
                    },
                }
            )
    score = audit_arm(rows, keys, "single")
    assert score["counts"]["resolved"] == 3 and score["cost_per_resolution"] is None
    assert score["abstention"] == 1 and not qualifies(score)
    rows[1]["observation"]["status"] = "invalid"
    assert audit_arm(rows, keys, "single")["abstention"] == 2 / 3
    with pytest.raises(ValueError):
        audit_arm(rows[:-1], keys, "single")
    with pytest.raises(ValueError):
        audit_arm([*rows[:-1], rows[0]], keys, "single")
    for k, v in (("input_tokens", 2049), ("output_tokens", 193), ("duration_s", 181.0)):
        bad = deepcopy(rows)
        bad[0]["observation"][k] = v
        with pytest.raises(ValueError):
            audit_arm(bad, keys, "single")
