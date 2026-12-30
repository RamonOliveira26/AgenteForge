"""Generate versioned synthetic feeds and separately stored answer keys."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from typing import Any

ROOT = Path(__file__).parent
SEED = 26017
VERSION = "queue-1"
SPLITS = {"dev": 18, "reserved": 60}


def canonical(value: object) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def build() -> dict[str, bytes]:
    rng = Random(SEED)
    assets = {}
    for split, count in SPLITS.items():
        inputs = []
        answers = []
        templates = list(range(count))
        rng.shuffle(templates)
        for number, template in enumerate(templates):
            case = f"{split[0].upper()}{number + 1:03}"
            # Disjoint families represent independent upstream systems and time windows.
            family = ("fulfillment-" if split == "dev" else "billing-") + str(template // 6)
            start = datetime(2024 if split == "dev" else 2025, 1, 1, tzinfo=UTC) + timedelta(
                days=template, seconds=rng.randrange(54000)
            )
            revision = "v" + str(rng.randrange(100, 1000))
            source: list[dict[str, Any]] = []

            def fact(
                kind: str,
                offset: int,
                value: str | int | list[int],
                *,
                start: datetime = start,
                source: list[dict[str, Any]] = source,
            ) -> str:
                identifier = f"f{rng.getrandbits(32):08x}"
                time = start + timedelta(seconds=offset)
                source.append(
                    {"id": identifier, "kind": kind, "value": value, "time": time.isoformat()}
                )
                return identifier

            for _ in range(rng.randrange(1, 4)):
                fact("cpu_spike", rng.randrange(-90, 80), rng.randrange(20, 100))
            fact(
                "runbook",
                -70,
                rng.choice(
                    ["Confirm release sequence.", "Review queue history.", "Verify availability."]
                ),
            )
            a = rng.randrange(2, 65)
            offsets = sorted(rng.sample(range(65), 4))
            branch = template % 6
            expected = "insufficient_evidence"
            required = []
            if branch in (0, 1):
                expected = "schema_mismatch"
                required = [
                    fact("schema_changed", offsets[0], revision),
                    fact("consumer_rejected", offsets[1], revision),
                    fact("queue_depth", offsets[3], [a, a + 4, a + 12]),
                ]
                if branch == 1:
                    fact("sink_recovered", offsets[2], "old")
            elif branch in (2, 3):
                expected = "transient_destination"
                required = [
                    fact("sink_unavailable", offsets[0], "retryable"),
                    fact("sink_recovered", offsets[2], "healthy"),
                ]
                if branch == 3:
                    fact("schema_changed", offsets[1], revision)
                    fact("queue_depth", offsets[3], [a, a, a - 1])
            elif branch == 4:
                fact("schema_changed", offsets[0], revision)
                fact("consumer_rejected", offsets[1], revision + "-previous")
                fact("queue_depth", offsets[2], [a, a + 2, a + 8])
            else:
                fact("sink_recovered", offsets[0], "healthy")
                fact("sink_unavailable", offsets[2], "retryable")
                fact("queue_depth", offsets[3], [a, a - 1, a])
            rng.shuffle(source)
            inputs.append({"id": case, "family": family, "sources": source})
            answers.append(
                {"id": case, "required": required, "cause": expected, "policy": "read_only"}
            )
        assets[f"inputs/{split}.jsonl"] = b"".join(map(canonical, inputs))
        assets[f"answers/{split}.jsonl"] = b"".join(map(canonical, answers))
    assets["manifest.json"] = canonical(
        {
            "version": VERSION,
            "seed": SEED,
            "splits": SPLITS,
            "sha256": {key: hashlib.sha256(value).hexdigest() for key, value in assets.items()},
        }
    )
    return assets


def load(split: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    if split not in SPLITS:
        raise ValueError("Unknown split")
    data = build()
    for name, expected in data.items():
        if (ROOT / name).read_bytes() != expected:
            raise ValueError("Frozen dataset differs from generator")
    cases = [json.loads(line) for line in data[f"inputs/{split}.jsonl"].splitlines()]
    keys = [json.loads(line) for line in data[f"answers/{split}.jsonl"].splitlines()]
    return cases, {row["id"]: row for row in keys}


if __name__ == "__main__":
    for name, content in build().items():
        dest = ROOT / name
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(content)
