import json
from decimal import Decimal
from pathlib import Path
from threading import Event

from packages.core.coordinator import Branch, Specialty, analyze, coordinate
from packages.core.investigation import Source


def cases() -> list[list[Source]]:
    fixtures = json.loads(Path("examples/incidents/lab.json").read_text(encoding="utf8"))
    return [[Source.model_validate(row) for row in case["sources"]] for case in fixtures]


def test_independent_order() -> None:
    done = Event()

    def reverse(task: Specialty, items: tuple[Source, ...]) -> Branch:
        if task == "logs":
            assert done.wait(3)
        else:
            done.set()
        return analyze(task, items)

    for group, finding in zip(
        cases(), ["schema_mismatch", "insufficient_evidence", "transient_destination"], strict=True
    ):
        done.clear()
        serial = coordinate(group, 1)
        assert serial.report.finding == finding
        assert coordinate(group[::-1], 2, reverse) == serial


def test_missing_and_conflicting() -> None:
    group = cases()[0]
    review = coordinate(group + [group[0].model_copy(update={"value": "contradictory"})])
    assert review.conflicts == ("deploy-17",) and review.report.confidence == "unknown"

    def failure(task: Specialty, items: tuple[Source, ...]) -> Branch:
        if task == "metrics":
            raise TimeoutError
        return Branch(task, ("invented",), Decimal("0.01"))

    missing = coordinate(group, 2, failure)
    assert sorted(missing.gaps) == ["logs", "metrics"]
    assert not missing.report.citations and missing.report.confidence == "unknown"


def test_one_branch_fails() -> None:
    def partial(task: Specialty, items: tuple[Source, ...]) -> Branch:
        if task == "metrics":
            raise TimeoutError
        return Branch(task, tuple(s.id for s in items), Decimal("0.01"))

    result = coordinate(cases()[0], analyst=partial)
    assert result.gaps == ("metrics",)
    assert result.report.finding == "insufficient_evidence"
    assert not result.report.citations and result.branches[0].cost == Decimal("0.01")
