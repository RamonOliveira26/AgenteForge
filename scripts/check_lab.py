"""Run explicitly. Owns only a fresh, randomly named Compose project."""
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from lab import setup


def main() -> None:
    project = "af-test-" + secrets.token_hex(6)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "lab.env"
        setup(path)
        initial = path.read_bytes()
        setup(path)
        assert initial == path.read_bytes()
        env = {k: v for k, v in os.environ.items()
               if k not in {"DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD"}}
        env.update(LAB_API_PORT="0")

        def run(*args: str) -> str:
            result = subprocess.run(["docker", "compose", "-p", project, "-f", "compose.yaml",
                                     "--env-file", str(path), *args], env=env, check=True,
                                    stdout=subprocess.PIPE, text=True)
            return result.stdout.strip()

        def check() -> None:
            run("up", "-d", "--wait", "--wait-timeout", "120")
            address = run("port", "api", "8100")
            assert address.startswith("127.0.0.1:")
            with urlopen(f"http://{address}/readyz", timeout=10) as response:
                assert response.status == 200

        def sql(statement: str) -> str:
            return run("exec", "-T", "db", "psql", "-U", "forge", "-Atc", statement)

        try:
            run("config", "--quiet")
            run("build", "api")
            run("up", "-d", "--wait", "db", "queue")
            run("run", "--rm", "migrate")
            check()
            sql("CREATE TABLE marker (id int); INSERT INTO marker VALUES (42)")
            run("restart", "db", "queue")
            check()
            assert sql("SELECT id FROM marker") == "42"
            run("down")
            check()
            assert sql("SELECT id FROM marker") == "42"
            print("Setup, readiness, reconnect and volume persistence passed")
        finally:
            run("down", "--volumes")


if __name__ == "__main__":
    main()
