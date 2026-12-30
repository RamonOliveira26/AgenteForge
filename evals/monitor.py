"""Idempotent local event history, reconstructed from chronological windows."""

import argparse
import json
from pathlib import Path

from packages.core.drift import Window, examine, observations

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    data = parser.parse_args().path.read_bytes()
    windows = [Window.model_validate_json(line) for line in data.splitlines()]
    if len(windows) < 2:
        parser.error("Supply baseline and at least one comparison")
    baseline, *history = windows
    print(
        json.dumps(
            {
                "signals": examine(baseline, history),
                "latest": observations(baseline, history[-1]),
                "notice": "Observation only. Investigate before attribution.",
            },
            indent=2,
        )
    )
