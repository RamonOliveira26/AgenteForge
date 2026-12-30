"""Run the complete deterministic comparison before hardware-dependent validation."""

import subprocess

if __name__ == "__main__":
    subprocess.run(["uv", "run", "--no-sync", "python", "-m", "evals.benchmark"], check=True)
