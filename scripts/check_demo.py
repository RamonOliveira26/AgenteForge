"""Browser journey against isolated lab services using the checked-out web client."""
import os
import secrets
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from lab import setup


def main() -> None:
    project = "af-demo-" + secrets.token_hex(6)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "lab.env"
        setup(path)
        env = {k: v for k, v in os.environ.items() if k not in {"DB_PASSWORD", "QUEUE_PASSWORD"}}
        env.update(LAB_API_PORT="0")

        def run(*args: str) -> str:
            result = subprocess.run(["docker", "compose", "-p", project, "-f", "compose.yaml",
                                     "--env-file", str(path), *args], env=env, check=True,
                                    stdout=subprocess.PIPE, text=True)
            return result.stdout.strip()

        try:
            run("build", "api")
            run("up", "-d", "--wait", "api")
            run("exec", "-T", "api", "alembic", "upgrade", "head")
            run("exec", "-T", "api", "python", "-m", "packages.storage.lab")
            run("up", "-d", "--wait")
            env["AF_LAB_API"] = "http://" + run("port", "api", "8100")
            subprocess.run([shutil.which("node") or "node",
                            "node_modules/@playwright/test/cli.js", "test"],
                           cwd="apps/web", env=env, check=True)
        finally:
            run("down", "--volumes")


if __name__ == "__main__":
    main()
