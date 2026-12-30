import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        data = Path(folder) / "windows.jsonl"
        rows = [
            {
                "model": "sample",
                "revision": "a" * 64,
                "strategy": "single",
                "environment": "lab",
                "start": f"2026-03-0{i}T00:00:00Z",
                "end": f"2026-03-0{i + 1}T00:00:00Z",
                "n": 50,
                "supported": 40 if i in (1, 5) else 25,
                "groups": {"other": 50},
            }
            for i in range(1, 6)
        ]
        data.write_text("".join(json.dumps(row) + "\n" for row in rows))
        cmd = ["uv", "run", "--no-sync", "python", "-m", "evals.monitor", str(data)]
        result = subprocess.check_output(cmd)
        assert result == subprocess.check_output(cmd)
        assert [s["state"] for s in json.loads(result)["signals"]] == ["firing", "resolved"]
        print("Equivalent windows, persistence, deduplication and resolution passed")
