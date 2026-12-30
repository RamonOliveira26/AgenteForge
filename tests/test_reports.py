import json
from pathlib import Path

import pytest

from packages.core.investigation import Rules, Source
from packages.core.reports import ground, markdown


def test_grounded() -> None:
    case = json.loads(Path("examples/incidents/lab.json").read_text(encoding="utf8"))[0]
    evidence = [Source.model_validate(s) for s in case["sources"]]
    report = Rules().investigate(evidence)
    assert ground(report, evidence).probable_cause == "schema_mismatch"
    invalid = report.model_copy(update={"citations": ["invented"]})
    with pytest.raises(ValueError):
        ground(invalid, evidence)
    partial = report.model_copy(update={"citations": report.citations[:-1]})
    assert ground(partial, evidence).probable_cause is None
    conflict = evidence + [evidence[0].model_copy(update={"value": "contradictory"})]
    assert ground(report, conflict).confidence == "unknown"
    private = report.model_copy(update={"limitations": "Contact owner@example.org"})
    clean = ground(private, evidence)
    assert "owner@" not in markdown(clean) and "owner@" not in clean.model_dump_json()
