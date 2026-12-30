"""Bounded, source-backed parallel review with a deterministic evidence join."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from packages.core.investigation import Report, Rules, Source

Specialty = Literal["logs", "metrics"]
TASKS: dict[Specialty, frozenset[str]] = {
    "logs": frozenset(
        {"schema_changed", "consumer_rejected", "sink_unavailable", "sink_recovered", "runbook"}
    ),
    "metrics": frozenset({"queue_depth", "cpu_spike"}),
}


@dataclass(frozen=True)
class Branch:
    name: Specialty
    citations: tuple[str, ...]
    cost: Decimal | None
    missing: bool = False


@dataclass(frozen=True)
class Review:
    report: Report
    branches: tuple[Branch, ...]
    conflicts: tuple[str, ...]
    gaps: tuple[str, ...]


def analyze(name: Specialty, items: tuple[Source, ...]) -> Branch:
    return Branch(name, tuple(sorted({s.id for s in items})), None, False)


def coordinate(
    sources: list[Source],
    limit: int = 2,
    analyst: Callable[[Specialty, tuple[Source, ...]], Branch] = analyze,
) -> Review:
    if limit not in (1, 2) or len(sources) > 256:
        raise ValueError("Task limit")
    evidence, conflicts = normalize(sources)

    def execute(task: Specialty) -> Branch:
        return run_branch(task, evidence, analyst)

    with ThreadPoolExecutor(max_workers=limit) as pool:
        branches = tuple(pool.map(execute, TASKS))
    return review(evidence, conflicts, branches)


def normalize(sources: list[Source]) -> tuple[tuple[Source, ...], set[str]]:
    if len(sources) > 256:
        raise ValueError("Source limit")
    known: dict[str, Source] = {}
    conflicts = set()
    for source in sources:
        if source.id in known and source != known[source.id]:
            conflicts.add(source.id)
        known[source.id] = source
    evidence = tuple(
        sorted((s for s in known.values() if s.id not in conflicts), key=lambda s: (s.time, s.id))
    )

    return evidence, conflicts


def run_branch(
    task: Specialty,
    evidence: tuple[Source, ...],
    analyst: Callable[[Specialty, tuple[Source, ...]], Branch] = analyze,
) -> Branch:
    items = tuple(s for s in evidence if s.kind in TASKS[task])
    try:
        result = analyst(task, items)
        if result.name != task or not set(result.citations) <= {s.id for s in items}:
            raise ValueError("Unknown source")
        if result.cost is not None and (not result.cost.is_finite() or result.cost < 0):
            raise ValueError("Invalid cost")
        return result
    except (TimeoutError, ValueError, RuntimeError):
        return Branch(task, (), None, True)


def review(
    evidence: tuple[Source, ...], conflicts: set[str], branches: tuple[Branch, ...]
) -> Review:
    if sorted(b.name for b in branches) != sorted(TASKS):
        raise ValueError("Incomplete branch set")
    gaps = tuple(branch.name for branch in branches if branch.missing)
    cited = {key for branch in branches for key in branch.citations}
    reviewed = [s for s in evidence if s.id in cited]
    report = Rules().investigate(reviewed)
    if conflicts or gaps:
        report = Report(
            finding="insufficient_evidence",
            citations=[],
            confidence="unknown",
            limitations="Incomplete or conflicting evidence.",
            next_action="Reconcile missing or conflicting sources.",
        )
    return Review(report, branches, tuple(sorted(conflicts)), gaps)
