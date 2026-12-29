import json
from pathlib import Path

import pytest

from packages.core.investigation import Rules, Source

CASES = json.loads(Path("examples/incidents/lab.json").read_text(encoding="utf8"))


def sources(index: int) -> list[Source]:
    return [Source(**item) for item in CASES[index]["sources"]]


def test_cases() -> None:
    provider = Rules()
    first = provider.investigate(sources(0)[::-1])
    assert first.finding == "schema_mismatch"
    assert first.citations == ["deploy-17", "log-042", "metric-09"]
    assert first.mode == "simulation"
    assert provider.investigate(sources(1)).finding == "insufficient_evidence"
    assert provider.investigate(sources(2)).finding == "transient_destination"


@pytest.mark.parametrize("missing", ["deploy-17", "log-042", "metric-09"])
def test_abstain(missing: str) -> None:
    result = Rules().investigate([item for item in sources(0) if item.id != missing])
    assert result.finding == "insufficient_evidence"
    assert not result.citations
