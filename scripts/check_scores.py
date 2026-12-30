"""Read the same file format consumed by the offline evaluator."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> None:
    with TemporaryDirectory() as folder:
        results = Path(folder) / "sample.jsonl"
        results.write_text(
            json.dumps({"id": "D001", "status": "timeout", "duration_s": 180}) + "\n",
            encoding="utf8",
        )
        output = subprocess.check_output(
            ["uv", "run", "--no-sync", "python", "-m", "evals.score", str(results)], text=True
        )
        summary = json.loads(output)
        assert summary["counts"]["n"] == summary["counts"]["errors"] == 18
        assert summary["mean_duration_s"] == 180 and summary["duration_count"] == 1
        assert summary["citation_precision"] is None and summary["source_coverage"] == 0
        assert summary["cost_per_resolution"] is None and summary["resolution_rate"] == 0
        print("Score CLI, timeout, missing cases and unavailable denominators passed")


if __name__ == "__main__":
    main()
