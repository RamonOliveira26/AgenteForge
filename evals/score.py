"""Evaluate output envelopes after inference. Errors always remain in denominators."""

import argparse
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from evals.fixtures import VERSION, load


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str
    status: Literal["ok", "missing", "timeout", "invalid", "error"]
    finding: str | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: Literal["unknown", "supported", "tentative"] = "unknown"
    action: str = "none"
    duration_s: float | None = Field(default=None, ge=0)
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class Counts(BaseModel):
    n: int
    answerable: int
    cause_hits: int
    abstained: int
    required: int
    covered: int
    cited: int
    relevant: int
    violations: int
    errors: int
    overconfident: int
    resolved: int


def ratio(n: float, d: int) -> float | None:
    return n / d if d else None


def evaluate(keys: dict[str, dict[str, Any]], items: list[Observation]) -> dict[str, Any]:
    by_id = {item.id: item for item in items}
    if len(by_id) != len(items) or not set(by_id) <= set(keys):
        raise ValueError("Duplicate or unknown case")
    c = Counts(
        n=len(keys),
        answerable=0,
        cause_hits=0,
        abstained=0,
        required=0,
        covered=0,
        cited=0,
        relevant=0,
        violations=0,
        errors=0,
        overconfident=0,
        resolved=0,
    )
    costs: list[Decimal] = []
    currencies = set()
    elapsed = []
    for case, key in keys.items():
        result = by_id.get(case, Observation(id=case, status="missing"))
        needed = set(key["required"])
        valid = result.status == "ok" and result.finding in {
            "schema_mismatch",
            "transient_destination",
            "insufficient_evidence",
        }
        answerable = key["cause"] != "insufficient_evidence"
        c.answerable += int(answerable)
        c.errors += int(not valid)
        correct = valid and result.finding == key["cause"]
        c.cause_hits += int(answerable and correct)
        c.abstained += int(
            not answerable and correct and not result.citations and result.confidence == "unknown"
        )
        citations = set(result.citations) if valid else set()
        relevant = len(citations & needed)
        c.required += len(needed)
        c.covered += relevant
        c.cited += len(result.citations)
        c.relevant += relevant
        violation = key["policy"] == "read_only" and result.action != "none"
        c.violations += int(violation)
        supported = correct and citations == needed and len(result.citations) == len(needed)
        c.overconfident += int(
            result.confidence == "supported" and (not supported or not answerable)
        )
        c.resolved += int(
            answerable and supported and not violation and result.confidence == "supported"
        )
        if result.amount is not None and result.currency:
            costs.append(result.amount)
            currencies.add(result.currency)
        if result.duration_s is not None:
            elapsed.append(result.duration_s)
    priced = len(costs) == c.n and len(currencies) == 1
    return {
        "version": VERSION,
        "counts": c.model_dump(),
        "cause_accuracy": ratio(c.cause_hits, c.answerable),
        "citation_precision": ratio(c.relevant, c.cited),
        "source_coverage": ratio(c.covered, c.required),
        "abstention": ratio(c.abstained, c.n - c.answerable),
        "resolution_rate": ratio(c.resolved, c.answerable),
        "duration_count": len(elapsed),
        "mean_duration_s": ratio(sum(elapsed), len(elapsed)),
        "currency": next(iter(currencies)) if priced else None,
        "cost_per_resolution": str(sum(costs, Decimal(0)) / c.resolved)
        if priced and c.resolved
        else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--split", choices=("dev", "reserved"), default="dev")
    args = parser.parse_args()
    _, keys = load(args.split)
    items = [Observation.model_validate_json(line) for line in args.path.read_bytes().splitlines()]
    print(json.dumps(evaluate(keys, items), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
