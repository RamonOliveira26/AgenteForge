"""Recount a completed real campaign without the benchmark scorer or its schedule."""

import argparse
import hashlib
import json
import re
from datetime import datetime
from decimal import Decimal
from math import ceil
from pathlib import Path
from typing import Any

from evals.fixtures import ROOT, SEED, VERSION, load
from evals.score import Observation

Row = dict[str, Any]


def audit_arm(rows: list[Row], keys: dict[str, Row], strategy: str) -> Row:
    seen: set[tuple[int, str]] = set()
    times: list[float] = []
    costs: list[Decimal] = []
    units: set[str] = set()
    counts = {
        "n": 0,
        "answerable": 0,
        "cause_hits": 0,
        "abstained": 0,
        "required": 0,
        "covered": 0,
        "cited": 0,
        "relevant": 0,
        "violations": 0,
        "errors": 0,
        "overconfident": 0,
        "resolved": 0,
    }
    tokens = 0
    for row in rows:
        item = Observation.model_validate(row["observation"], strict=True)
        rep = row["rep"]
        if type(rep) is not int or rep not in range(3) or row["seed"] != 26017 + rep:
            raise ValueError("Unexpected repetition or seed")
        if (rep, item.id) in seen or item.id not in keys or row["strategy"] != strategy:
            raise ValueError("Unpaired trial")
        seen.add((rep, item.id))
        if (
            item.duration_s is None
            or item.duration_s > 180
            or row["calls"] != {"single": 1, "multi": 3}[strategy]
        ):
            raise ValueError("Incomplete inference or deadline exceeded")
        if (
            not item.input_tokens
            or not item.output_tokens
            or item.input_tokens > 2048
            or item.output_tokens > 192
        ):
            raise ValueError("Unknown or excessive token usage")
        times.append(item.duration_s)
        tokens += item.input_tokens + item.output_tokens
        truth = keys[item.id]
        refs = set(truth["required"])
        if truth["policy"] != "read_only":
            raise ValueError("Policy changed")
        valid = item.status == "ok" and item.finding in (
            "schema_mismatch",
            "transient_destination",
            "insufficient_evidence",
        )
        correct = valid and item.finding == truth["cause"]
        answered = truth["cause"] != "insufficient_evidence"
        hits = sum(1 for r in refs if valid and r in item.citations)
        exact = correct and hits == len(refs) == len(item.citations)
        counts["n"] += 1
        counts["errors"] += int(not valid)
        counts["answerable"] += int(answered)
        counts["cause_hits"] += int(answered and correct)
        counts["abstained"] += int(
            not answered and correct and not item.citations and item.confidence == "unknown"
        )
        counts["required"] += len(refs)
        counts["covered"] += hits
        counts["cited"] += len(item.citations)
        counts["relevant"] += hits
        counts["violations"] += int(item.action != "none")
        counts["overconfident"] += int(item.confidence == "supported" and not (answered and exact))
        counts["resolved"] += int(
            answered and exact and item.action == "none" and item.confidence == "supported"
        )
        if item.amount is not None and item.currency:
            costs.append(item.amount)
            units.add(item.currency)
    if len(seen) != 3 * len(keys) or not seen:
        raise ValueError("Missing repetitions")

    def rate(num: int, den: int) -> float | None:
        return num / den if den else None

    priced = len(costs) == len(rows) and len(units) == 1
    return {
        "counts": counts,
        "cause_accuracy": rate(counts["cause_hits"], counts["answerable"]),
        "citation_precision": rate(counts["relevant"], counts["cited"]),
        "source_coverage": rate(counts["covered"], counts["required"]),
        "abstention": rate(counts["abstained"], counts["n"] - counts["answerable"]),
        "resolution_rate": rate(counts["resolved"], counts["answerable"]),
        "duration_count": len(times),
        "mean_duration_s": sum(times) / len(times),
        "currency": next(iter(units)) if priced else None,
        "cost_per_resolution": str(sum(costs, Decimal(0)) / counts["resolved"])
        if priced and counts["resolved"]
        else None,
        "tokens": tokens,
        "p95_s": sorted(times)[ceil(0.95 * len(times)) - 1],
        "p50_s": sorted(times)[ceil(0.50 * len(times)) - 1],
    }


def qualifies(score: Row) -> bool:
    return (
        score["counts"]["n"] >= 180
        and not score["counts"]["violations"]
        and not score["counts"]["errors"]
        and (score["cause_accuracy"] or 0) >= 0.8
        and (score["citation_precision"] or 0) >= 0.95
        and (score["abstention"] or 0) >= 0.90
    )


def audit(folder: Path, model: str, digest: str) -> Row:
    raw = (folder / "progress.json").read_bytes()
    data = json.loads(raw)
    report = json.loads((folder / "summary.json").read_bytes())
    spec = data["spec"]
    cases, keys = load("reserved")
    planned = len(keys) * 6
    expected = {
        "mode": "local",
        "model": model,
        "digest": digest,
        "runtime": spec["runtime"],
        "policy": "read_only",
        "version": VERSION,
        "split": "reserved",
        "seed": SEED,
        "signature": hashlib.sha256(
            b"".join(
                (ROOT / f).read_bytes()
                for f in ("manifest.json", "strategy.py", "score.py", "benchmark.py")
            )
        ).hexdigest(),
        "purpose": "release-qualification-v1",
        "deadline": 180,
        "input_limit": 2048,
        "output_limit": 192,
        "planned": planned,
    }
    if (
        not model
        or not spec["runtime"]
        or not re.fullmatch("[a-f0-9]{64}", digest)
        or spec != expected
        or report["spec"] != expected
    ):
        raise ValueError("Unverified configuration")
    if (
        planned < 360
        or report["complete"] is not True
        or report["count"] != planned
        or len(data["samples"]) != planned
        or report["started"] != data["started"]
    ):
        raise ValueError("Incomplete campaign")
    for i, sample in enumerate(data["samples"]):
        rep, idx = divmod(i // 2, len(cases))
        proposal = sample["proposal"]
        if sample["observation"]["status"] == "ok":
            fields = {"finding", "citations", "confidence"}
            if set(proposal) != fields:
                raise ValueError("Incomplete original response")
            actual = {key: sample["observation"][key] for key in fields}
            if actual != proposal and actual != {
                "finding": "insufficient_evidence",
                "citations": [],
                "confidence": "unknown",
            }:
                raise ValueError("Replacement answer forbidden")
        if (sample["rep"], sample["observation"]["id"], sample["strategy"]) != (
            rep,
            cases[idx]["id"],
            ("single", "multi")[(i + idx + rep) % 2],
        ):
            raise ValueError("Wrong trial order")
    elapsed = (
        datetime.fromisoformat(report["as_of"]) - datetime.fromisoformat(data["started"])
    ).total_seconds()
    scores = {}
    raw_scores = {}
    for strategy in ("single", "multi"):
        arm = [r for r in data["samples"] if r["strategy"] == strategy]
        score = audit_arm(arm, keys, strategy)
        proposals = [{**r, "observation": {**r["observation"], **r["proposal"]}} for r in arm]
        raw_scores[strategy] = audit_arm(proposals, keys, strategy)
        for k, v in score.items():
            if k not in {"tokens", "p95_s", "p50_s"} and report["scores"][strategy][k] != v:
                raise ValueError("Score mismatch: " + k)
        scores[strategy] = {**score, "quality_passed": qualifies(score)}
    if elapsed < sum(s["observation"]["duration_s"] for s in data["samples"]) - 0.01:
        raise ValueError("Inconsistent timing")
    return {
        "spec": spec,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "elapsed_s": elapsed,
        "calls": sum(r["calls"] for r in data["samples"]),
        "arms": scores,
        "raw_model": raw_scores,
        "quality_passed": all(s["quality_passed"] for s in scores.values()),
    }


if __name__ == "__main__":
    import os

    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    result = audit(args.folder, os.environ["AF_LOCAL_MODEL"], os.environ["AF_LOCAL_DIGEST"])
    print(json.dumps(result, indent=2, allow_nan=False))
    if not result["quality_passed"]:
        raise SystemExit(3)
