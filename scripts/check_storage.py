"""Exercise lab migration and persistence in an isolated Compose project."""
import json
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.request import Request, urlopen

from lab import setup


def main() -> None:
    project = "af-db-" + secrets.token_hex(6)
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

        def get(route: str) -> Any:
            with urlopen(base + route, timeout=10) as response:
                return json.load(response)

        try:
            run("build", "api")
            run("up", "-d", "--wait", "api")
            run("exec", "-T", "api", "alembic", "upgrade", "head")
            for _ in range(2):
                run("exec", "-T", "api", "python", "-m", "packages.storage.lab")
            counts = run("exec", "-T", "db", "psql", "-U", "forge", "-Atc",
                         "SELECT (SELECT count(*) FROM organizations), "
                         "(SELECT count(*) FROM workflow_versions), (SELECT count(*) FROM incidents)")
            assert counts == "1|1|3"
            base = "http://" + run("port", "api", "8100")
            discovery = get("/api/v1/lab")
            assert len(discovery["incidents"]) == 3
            case = get("/api/v1/incidents/INC-001")
            assert case["incident_id"] == "INC-001"
            payload = {"incident_id": case["incident_id"], "strategy": "single",
                       "workflow_version_id": discovery["workflow_version_id"]}
            request = Request(base + "/api/v1/runs", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json", "Idempotency-Key": "abc"})
            with urlopen(request, timeout=10) as response:
                assert response.status == 202
                location = response.headers["Location"]
                snapshot = json.load(response)
            assert location == "/api/v1/runs/" + snapshot["id"]
            run("restart", "api")
            run("up", "-d", "--wait", "api")
            base = "http://" + run("port", "api", "8100")
            assert get(location) == snapshot
            assert get("/api/v1/incidents/INC-001") == case
            print("Migration, double seed, admission and API restart passed")
        finally:
            run("down", "--volumes")


if __name__ == "__main__":
    main()
