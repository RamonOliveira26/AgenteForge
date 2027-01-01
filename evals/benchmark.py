"""Counterbalanced local-only benchmark with atomic progress and case-cluster bootstrap."""

import argparse
import hashlib
import json
import os
import platform
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from statistics import mean
from typing import Any

from evals.fixtures import ROOT, SEED, VERSION, canonical, load
from evals.score import Observation, evaluate
from evals.strategy import DEADLINE, POLICY, TOTAL_INPUT, TOTAL_OUTPUT, perform
from packages.models.ollama import Ollama

STRATEGIES = ("single", "multi")


def schedule(keys: list[str]) -> list[tuple[int, str, str]]:
    return [
        (rep, case, strategy)
        for rep in range(3)
        for index, case in enumerate(keys)
        for strategy in (STRATEGIES if (index + rep) % 2 == 0 else STRATEGIES[::-1])
    ]


def atomic(path: Path, data: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_bytes(canonical(data))
    temp.replace(path)


def summarize(keys: dict[str, dict[str, Any]], samples: list[dict[str, Any]]) -> dict[str, Any]:
    scores = {}
    hits: dict[str, dict[str, list[int]]] = {}
    for strategy in STRATEGIES:
        observed = {}
        answers = {}
        hits[strategy] = {case: [] for case, key in keys.items() if key["required"]}
        for case, key in keys.items():
            for rep in range(3):
                answers[f"{case}-{rep}"] = key
        for sample in samples:
            if sample["strategy"] != strategy:
                continue
            item = Observation.model_validate(sample["observation"])
            label = f"{item.id}-{sample['rep']}"
            if label in observed or label not in answers:
                raise ValueError("Unknown or duplicate trial")
            observed[label] = item.model_copy(update={"id": label})
            if item.id in hits[strategy]:
                hits[strategy][item.id].append(
                    int(item.status == "ok" and item.finding == keys[item.id]["cause"])
                )
        scores[strategy] = evaluate(answers, list(observed.values()))
    if len(samples) == 6 * len(keys):
        differences = [
            mean(hits["multi"][case]) - mean(hits["single"][case]) for case in hits["single"]
        ]
        if differences:
            rng = Random(SEED)
            values = sorted(mean(rng.choices(differences, k=len(differences))) for _ in range(2000))
            scores["paired_cause_difference"] = {
                "point": mean(differences),
                "ci95": [values[49], values[1949]],
                "resamples": len(values),
            }
    return scores


def run(split: str, model: Ollama | None, limit: int | None) -> dict[str, Any]:
    cases, keys = load(split)
    ordered = {case["id"]: case for case in cases}
    plan = schedule(list(ordered))
    mode = "local" if model else "simulation"
    provider = model.probe(timeout=20) if model else None
    signature = hashlib.sha256(
        b"".join(
            (ROOT / name).read_bytes()
            for name in ("manifest.json", "strategy.py", "score.py", "benchmark.py")
        )
    ).hexdigest()
    spec = {
        "purpose": "release-qualification-v1",
        "mode": mode,
        "model": provider.model if provider else "rules-v1",
        "digest": provider.digest if provider else None,
        "runtime": provider.version if provider else platform.python_version(),
        "split": split,
        "version": VERSION,
        "signature": signature,
        "policy": POLICY,
        "seed": SEED,
        "input_limit": TOTAL_INPUT,
        "output_limit": TOTAL_OUTPUT,
        "deadline": DEADLINE,
        "planned": len(plan),
    }
    folder = Path(".agentforge/campaigns") / (
        mode + "-" + split + "-" + hashlib.sha256(canonical(spec)).hexdigest()[:16]
    )
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "progress.json"
    data: dict[str, Any] = (
        json.loads(path.read_bytes())
        if path.exists()
        else {"spec": spec, "samples": [], "started": datetime.now(UTC).isoformat()}
    )
    samples: list[dict[str, Any]] = data["samples"]
    if spec != data["spec"] or len(samples) > len(plan):
        raise ValueError("Different campaign")
    for index, sample in enumerate(samples):
        obs = Observation.model_validate(sample["observation"])
        if (sample["rep"], obs.id, sample["strategy"]) != plan[index]:
            raise ValueError("Invalid cursor")
    print(
        folder,
        "cursor",
        len(samples),
        "planned",
        len(plan),
        "local only, no provider charge",
        flush=True,
    )
    remaining = plan[len(samples) :]
    for rep, case, strategy in remaining[:limit]:
        trial = perform(ordered[case], strategy, model, SEED + rep)
        Observation.model_validate(trial["observation"])
        if model and trial["calls"] == 0:
            print("Local provider unavailable. Saving cursor.")
            break
        samples.append({"rep": rep, "strategy": strategy, "seed": SEED + rep, **trial})
        atomic(path, data)
        if len(samples) % 10 == 0:
            print(mode, len(samples), datetime.now(UTC).isoformat(), flush=True)
    complete = len(samples) == len(plan)
    result = {
        "spec": spec,
        "count": len(samples),
        "complete": complete,
        "started": data["started"],
        "as_of": datetime.now(UTC).isoformat(),
        "scores": summarize(keys, samples),
    }
    atomic(folder / "summary.json", result)
    print(json.dumps(result, indent=2))
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "reserved"], default="reserved")
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 0:
        parser.error("Limit must be non-negative")
    provider = (
        Ollama(os.environ["AF_LOCAL_MODEL"], os.environ["AF_LOCAL_DIGEST"]) if args.local else None
    )
    result = run(args.split, provider, args.limit)
    if not result["complete"]:
        raise SystemExit(2)
    print("Full schedule and result accounting passed", result["count"], flush=True)


if __name__ == "__main__":
    main()
