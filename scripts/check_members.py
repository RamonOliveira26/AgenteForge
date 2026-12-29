"""Exercise the live API with session fixtures inserted by a disposable database owner."""
import hashlib
import json
import os
import secrets
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from lab import setup
from realm import provision


def main() -> None:
    project = "af-members-" + secrets.token_hex(5)
    with TemporaryDirectory() as temp:
        env = Path(temp) / "lab.env"
        realm = Path(temp) / "forge-realm.json"
        setup(env)
        provision(realm)
        clean = {k: v for k, v in os.environ.items()
                 if k not in {"APP_PASSWORD", "QUEUE_PASSWORD", "DB_PASSWORD"}}
        clean.update(LAB_API_PORT="0", REALM_PATH=realm.as_posix())

        def run(*args: str) -> str:
            result = subprocess.run(["docker", "compose", "-p", project, "-f", "compose.yaml",
                                     "-f","ops/identity.yaml","--env-file",str(env),*args],
                                    env=clean, text=True, stdout=subprocess.PIPE, check=True)
            return result.stdout.strip()

        def sql(query: str) -> str:
            return run("exec", "-T", "db", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "forge", "-c", query)

        try:
            run("build","api")
            run("up","-d","--wait","db","queue")
            run("run","--rm","migrate")
            run("up","-d","--wait","api")
            base = "http://" + run("port","api","8100") + "/api/v1"
            users = {u["username"]:str(u["id"]) for u in json.loads(realm.read_text())["users"]}
            handles = {name: secrets.token_urlsafe(32) for name in users}
            issuer = "http://127.0.0.1:18180/realms/forge"
            for name, subject in users.items():
                digest = hashlib.sha256(handles[name].encode()).hexdigest()
                sql(f"INSERT INTO web_sessions (id,issuer,subject) VALUES ('{digest}','{issuer}','{subject}')")

            def call(who: str, method: str, route: str, body: object = None) -> tuple[int, str]:
                request = Request(base+route, data=json.dumps(body).encode() if body else None,
                                  headers={"Content-Type":"application/json","Origin":"http://127.0.0.1:5173",
                                           "Cookie":"af_session="+handles[who]}, method=method)
                try:
                    with urlopen(request,timeout=20) as response:
                        return response.status,response.read().decode()
                except HTTPError as exc:
                    return exc.code,exc.read().decode()

            def issue(subject: str) -> str:
                status, result = call("admin","POST","/invitations",{"subject":subject,"roles":["Viewer"]})
                assert status == 201, status
                return str(json.loads(result)["local_token"])

            token = issue(users["viewer"])
            sql("UPDATE invitations SET expires_at=now()-interval '1 minute'")
            assert call("viewer","POST","/invitations/redeem",{"token":token})[0] == 409
            token = issue(users["viewer"])
            assert call("approver","POST","/invitations/redeem",{"token":token})[0] == 409

            def accept(_: int) -> int:
                return call("viewer","POST","/invitations/redeem",{"token":token})[0]

            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(accept,range(2))) == [200,409]
            orgs = json.loads(call("viewer","GET","/organizations")[1])
            assert {o["name"] for o in orgs} == {"Aurora","Boreal"}
            for org in orgs:
                assert call("viewer","POST",f"/organizations/{org['id']}/select")[0] == 204
                result = call("viewer","GET","/incidents/INC-001")[0]
                assert result == (200 if org["name"] == "Aurora" else 404)
            assert call("viewer","POST",f"/organizations/{uuid4()}/select")[0] == 403
            admin = sql("SELECT id FROM users WHERE subject='"+users["admin"]+"'")
            viewer = sql("SELECT id FROM users WHERE subject='"+users["viewer"]+"'")
            update = {"roles":["Operator"],"active":True}
            assert call("admin","PUT","/members/"+admin,update)[0] == 403
            assert call("admin","PUT","/members/"+viewer,update)[0] == 204
            assert not json.loads(call("viewer","GET","/auth/me")[1])["authenticated"]
            assert call("admin","PUT","/members/"+viewer,{**update,"active":False})[0] == 204
            assert sql("SELECT count(*) FROM member_changes") == "5"
            print("Expiry, subject binding, one-time redemption, switch and revocation passed")
        finally:
            run("down","--volumes")


if __name__ == "__main__":
    main()
