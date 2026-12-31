"""Run on a dedicated runner with externally mounted, persistent receipts."""

import json
import os
import subprocess
import sys
from time import monotonic, sleep

from release_monitor import home
from tracking import atomic, utc


def watch() -> int:
    folder = home(os.environ["AF_TRUSTED_REVISION"])
    end = monotonic() + 26 * 3600
    last = monotonic()
    while monotonic() < end:
        try:
            result = subprocess.run(
                [sys.executable, "scripts/release_monitor.py"], timeout=110, check=False
            )
        except subprocess.TimeoutExpired:
            break
        if result.returncode not in (0, 3):
            break
        if not result.returncode:
            proof = json.loads((folder / "observations.json").read_bytes())
            if proof["status"] == "VERIFIED":
                return 0
            last = monotonic()
        if monotonic() - last > 150:
            break
        sleep(45)
    if (folder / "incident.json").exists():
        return 1
    atomic(
        folder / "incident.json",
        {
            "status": "INCIDENT_OPEN",
            "at": utc(),
            "reason": "monitor_lost",
            "job": os.environ["AF_MONITOR_JOB_URL"],
        },
    )
    return 1


if __name__ == "__main__":
    sys.exit(watch())
