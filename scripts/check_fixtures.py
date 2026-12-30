import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from lab import setup

if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        env = Path(temp) / "lab.env"
        setup(env)
        cmd = ["docker", "compose", "--env-file", str(env), "-f", "compose.yaml"]
        config = json.loads(subprocess.check_output([*cmd, "config", "--format", "json"]))
        worker = config["services"]["worker"]
        assert not worker.get("volumes") and not worker.get("privileged")
        subprocess.run([*cmd, "build", "api"], check=True)
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                worker["image"],
                "python",
                "-c",
                "from pathlib import Path; assert not Path('/srv/evals').exists() and not Path('/var/run/docker.sock').exists()",
            ],
            check=True,
        )
        print("Worker image and mounts exclude scoring keys passed")
