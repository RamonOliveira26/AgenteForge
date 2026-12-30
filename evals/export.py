"""Create an aggregate from a frozen reserved campaign in the private workspace."""

import argparse
import json
from datetime import datetime
from hashlib import sha256
from math import ceil
from pathlib import Path

from evals.benchmark import STRATEGIES, schedule, summarize
from evals.fixtures import ROOT, load
from packages.core.campaigns import Arm, Campaign


def report(folder: Path) -> Campaign:
    raw = (folder / "progress.json").read_bytes()
    progress = json.loads(raw)
    summary = json.loads((folder / "summary.json").read_bytes())
    spec = progress["spec"]
    cases, keys = load("reserved")
    plan = schedule([case["id"] for case in cases])
    rows = progress["samples"]
    if spec != summary["spec"] or spec["split"] != "reserved" or len(rows) > len(plan):
        raise ValueError("Expected reserved evaluation")
    for index, row in enumerate(rows):
        if (row["rep"], row["observation"]["id"], row["strategy"]) != plan[index]:
            raise ValueError("Incorrect schedule")
    scores = summarize(keys, rows)
    if scores != summary["scores"]:
        raise ValueError("Summary mismatch")
    arms = []
    for strategy in STRATEGIES:
        metrics = scores[strategy]
        obs = [s["observation"] for s in rows if s["strategy"] == strategy]
        times = sorted(item["duration_s"] for item in obs if item.get("duration_s") is not None)
        measured = bool(obs) and all(
            "input_tokens" in item and "output_tokens" in item for item in obs
        )
        arms.append(
            Arm(
                strategy="single" if strategy == "single" else "multi",
                count=len(obs),
                accuracy=metrics["cause_accuracy"],
                precision=metrics["citation_precision"],
                coverage=metrics["source_coverage"],
                abstention=metrics["abstention"],
                violations=metrics["counts"]["violations"],
                p50_s=times[ceil(len(times) * 0.5) - 1] if times else None,
                p95_s=times[ceil(len(times) * 0.95) - 1] if times else None,
                tokens=sum(i["input_tokens"] + i["output_tokens"] for i in obs)
                if measured
                else None,
                currency=metrics["currency"],
                cost_per_resolution=metrics["cost_per_resolution"],
                timeouts=sum(i["status"] == "timeout" for i in obs),
                invalid=sum(i["status"] not in {"ok", "timeout"} for i in obs),
                missing=len(plan) // 2 - len(obs),
            )
        )
    return Campaign(
        evidence=sha256(raw).hexdigest(),
        dataset=sha256((ROOT / "manifest.json").read_bytes()).hexdigest(),
        version=spec["version"],
        revision=spec["signature"],
        mode=spec["mode"],
        model=spec["model"],
        digest=spec["digest"],
        completed=len(rows) == len(plan),
        updated=datetime.fromisoformat(summary["as_of"]),
        arms=arms,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    result = report(parser.parse_args().folder)
    target = Path("examples/results")
    target.mkdir(parents=True, exist_ok=True)
    (target / (result.mode + ".json")).write_text(
        result.model_dump_json(indent=2) + "\n", encoding="utf8", newline="\n"
    )
    print("Aggregate evidence validation passed", result.mode, result.evidence)
