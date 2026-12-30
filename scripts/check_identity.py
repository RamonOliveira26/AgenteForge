"""Disposable Keycloak plus the actual lab login and cookie path."""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.request import urlopen

from lab import setup
from realm import provision


def main(pattern: str = 'identity.spec.ts') -> None:
    project = "af-auth-" + secrets.token_hex(6)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "lab.env"
        realm = Path(folder) / "forge-realm.json"
        setup(path)
        provision(realm)
        env = {k: v for k, v in os.environ.items() if k not in
               {"DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD", "INVITE_SECRET"}}
        env.update(LAB_API_PORT="0", REALM_PATH=realm.as_posix())

        def run(*args: str) -> str:
            result = subprocess.run(["docker", "compose", "-p", project, "-f", "compose.yaml",
                                     "-f", "ops/identity.yaml", "--env-file", str(path), *args],
                                    env=env, check=True, stdout=subprocess.PIPE, text=True)
            return result.stdout.strip()

        try:
            run("build", "api")
            run("up", "-d", "--wait", "db", "queue", "identity")
            run("run", "--rm", "migrate")
            run("up", "-d", "--wait", "api", "worker","readers","tickets")
            env["AF_LAB_API"] = "http://" + run("port", "api", "8100")
            deadline = monotonic() + 240
            while monotonic() < deadline:
                try:
                    with urlopen("http://127.0.0.1:18180/realms/forge/.well-known/openid-configuration",
                                 timeout=5) as response:
                        if response.status == 200:
                            break
                except OSError:
                    sleep(2)
            else:
                raise RuntimeError("Keycloak startup failed")
            run("exec", "-T", "api", "python", "-c", """
from apps.api.auth import ISSUER, digest
from packages.core.runtime import Settings
from packages.storage.lab import connect
from urllib.request import urlopen, Request
import json
with connect(Settings()) as db:
    db.execute("INSERT INTO web_sessions(id,issuer,subject,expires_at) VALUES(%s,%s,'expired',now()-interval '1 second')",
               (digest('expired-fixture'),ISSUER))
request = Request('http://localhost:8100/api/v1/auth/me',headers={'Cookie':'af_session=expired-fixture'})
assert not json.load(urlopen(request))['authenticated']
""")
            subprocess.run(["node", "node_modules/@playwright/test/cli.js", "test",
                            pattern], cwd="apps/web", env=env, check=True)
            logs = run("logs", "--no-color", "api", "worker", "identity", "tickets", "readers")
            values = [line.partition("=")[2] for line in path.read_text().splitlines() if "=" in line]
            values.extend(user["credentials"][0]["value"] for user in json.loads(realm.read_text())["users"])
            if any(value and value in logs for value in values):
                raise RuntimeError("Lab credential in service logs")
            print("Service log credential check passed")
        except (subprocess.CalledProcessError, RuntimeError):
            print(run("ps", "--format", "{{.Service}} {{.State}}"), file=sys.stderr)
            raise
        finally:
            run("down", "--volumes")


if __name__ == "__main__":
    main()
