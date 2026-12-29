"""Exercise lab migration and persistence in an isolated Compose project."""
import json
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lab import setup


def main() -> None:
    project = "af-db-" + secrets.token_hex(6)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "lab.env"
        setup(path)
        env = {k: v for k, v in os.environ.items() if k not in {"DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD"}}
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
            run("up", "-d", "--wait", "db", "queue")
            for _ in range(2):
                run("run", "--rm", "migrate")
            run("up", "-d", "--wait", "api")
            counts = run("exec", "-T", "db", "psql", "-U", "forge", "-Atc",
                         "SELECT (SELECT count(*) FROM organizations), "
                         "(SELECT count(*) FROM workflow_versions), (SELECT count(*) FROM incidents)")
            assert counts == "2|1|3"
            admins = run("exec", "-T", "db", "psql", "-U", "forge", "-Atc", """
                SELECT count(DISTINCT tenant_id) FROM memberships
                WHERE 'Admin'=ANY(roles) AND status='active'
            """)
            assert admins == "2"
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
            run("exec", "-T", "db", "psql", "-U", "forge", "-c", """
                UPDATE memberships SET status='disabled' WHERE user_id IN
                (SELECT id FROM users WHERE issuer='urn:agentforge:lab' AND subject='operator')
            """)
            try:
                get(location)
            except HTTPError as exc:
                assert exc.code == 403
            else:
                raise AssertionError("Revoked member still had read access")
            run("exec", "-T", "api", "python", "-c", """
from apps.worker.investigation import tick
from packages.core.runtime import Settings
assert tick(Settings())
""")
            outcome = run("exec", "-T", "db", "psql", "-U", "forge", "-Atc", """
                SELECT r.state,e.kind FROM runs r JOIN events e ON e.run_id=r.id
                AND e.tenant_id=r.tenant_id ORDER BY e.sequence DESC LIMIT 1
            """)
            assert outcome == "cancelled|permission_revoked"
            print("Immediate read denial and worker revocation passed")
            run("exec", "-T", "db", "psql", "-U", "forge", "-v", "ON_ERROR_STOP=1", "-c", """
                INSERT INTO incidents(tenant_id,incident_id,title,observed_at,seed,sources)
                SELECT id,'INC-001','Boreal only',now(),17,'[]' FROM organizations
                    WHERE name='Boreal';
                GRANT INSERT,UPDATE,DELETE ON incidents TO forge_app;
            """)
            ids = run("exec", "-T", "db", "psql", "-U", "forge", "-Atc",
                      "SELECT id FROM organizations ORDER BY name").splitlines()
            assert len(ids) == 2
            test = Path("tests/integration/row_security.py").read_text(encoding="utf8")
            print(run("exec", "-T", "api", "python", "-c", test, *ids))
        finally:
            run("down", "--volumes")


if __name__ == "__main__":
    main()
