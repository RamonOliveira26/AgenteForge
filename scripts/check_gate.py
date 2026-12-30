"""Run the external interface without any supplied approval material."""

import json
import os
import subprocess

if __name__ == "__main__":
    env = {k: v for k, v in os.environ.items() if not k.startswith("AF_GATE_")}
    p = subprocess.run(
        ["uv", "run", "--no-sync", "python", "-m", "scripts.readiness"],
        capture_output=True,
        env=env,
        check=False,
    )
    assert p.returncode == 2 and json.loads(p.stdout)["status"] == "BLOCKED"
    print("Missing trust and release input denial passed")
