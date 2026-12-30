"""Exercise the live API with session fixtures inserted by a disposable database owner."""
import hashlib
import json
import os
import secrets
import subprocess
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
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

            def call(who: str, method: str, route: str, body: object = None, key: str = "") -> tuple[int, str]:
                cookie = "af_session="+handles[who]
                with urlopen(Request(base+"/csrf",headers={"Cookie":cookie}),timeout=10) as csrf:
                    proof = json.load(csrf)["token"]
                request = Request(base+route, data=json.dumps(body).encode() if body else None,
                                  headers={"Content-Type":"application/json","Origin":"http://127.0.0.1:5173",
                                           "Idempotency-Key":key or str(uuid4()),"Cookie":cookie,"X-CSRF-Token":proof}, method=method)
                try:
                    with urlopen(request,timeout=20) as response:
                        return response.status,response.read().decode()
                except HTTPError as exc:
                    return exc.code,exc.read().decode()

            def issue(subject: str) -> str:
                payload = {"subject":subject,"roles":["Viewer"]}
                key = str(uuid4())
                status, result = call("admin","POST","/invitations",payload,key)
                assert call("admin","POST","/invitations",payload,key) == (status,result)
                assert status == 201, status
                return str(json.loads(result)["local_token"])

            shape = {"type":"object","properties":{"case":{"type":"string"}},"required":["case"]}
            draft = {"name":"Queue investigator","objective":"Check queue",
                     "input_schema":shape,"output_schema":shape,"max_steps":5}
            assert call("operator","POST","/agents",draft)[0] == 403
            assert call("admin","POST","/agents",{**draft,"max_steps":-1})[0] == 422
            code, raw = call("admin","POST","/agents",draft)
            assert code == 201,code
            agent = json.loads(raw)
            route = "/agents/"+agent["id"]
            assert call("admin","POST","/agents",{**draft,"name":"QUEUE investigator"})[0] == 409
            assert call("viewer","GET",route)[0] == 404
            assert not json.loads(call("viewer","GET","/agents")[1])["items"]

            def edit(n: int) -> int:
                return call("admin","PUT",route,{
                    "expected_revision":1, "draft":{**draft,"objective":f"Check queue {n}"}
                })[0]

            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(edit,range(2))) == [200,409]
            assert len(json.loads(call("admin","GET","/agents?q=queue")[1])["items"]) == 1
            assert call("admin","DELETE",route+"?expected_revision=2",{"archive":True})[0] == 200
            assert json.loads(call("admin","GET",route)[1])["state"] == "archived"
            assert not json.loads(call("admin","GET","/agents?q=queue")[1])["items"]
            print("Ownership, validation, concurrent edits and archive passed")
            definition = {"system":"Cite evidence","template":"Case {{case}}","output":"json",
                          "parameters":{"case":"text"},"example":{"case":"INC-001"}}
            submission = {"definition":definition,"name":"queue","expected_revision":0}
            status, raw = call("admin","POST","/prompts",submission)
            assert status == 201,status
            first=json.loads(raw)["id"]
            prompt_path="/prompts/"+first
            assert call("admin","POST","/prompts",submission)[0]==409
            assert call("viewer","GET",prompt_path)[0]==404
            assert call("admin","POST",prompt_path+"/preview",{"missing":42})[0]==422
            literal={"case":"{{3+7}}"}
            assert json.loads(call("admin","POST",prompt_path+"/preview",literal)[1])["user"]=='Case "{{3+7}}"'
            changed = {**submission,"expected_revision":1,"definition":{**definition,"system":"Check sources"}}
            second=json.loads(call("admin","POST","/prompts",changed)[1])["id"]
            assert "Check sources" in call("admin","GET",f"/prompts/{second}/diff?previous={first}")[1]
            assert len(json.loads(call("admin","GET","/prompts?parameter=case")[1])["items"])==2
            assert sql("SELECT has_table_privilege('forge_app','prompts','UPDATE')")=="f"
            print("Immutable prompt versions, preview, use and diff passed")
            _, raw=call("admin","POST","/agents",{**draft,"name":"Published"})
            publishing="/agents/"+json.loads(raw)["id"]
            publish={"expected_revision":1,"temperature":0.0,"model":"local",
                     "prompt_id":first,"policy":"lab-readonly"}
            assert call("admin","POST",publishing+"/versions",{**publish,"prompt_id":str(uuid4())})[0]==404
            assert call("operator","POST",publishing+"/versions",publish)[0]==403

            def submit_version(_: int) -> tuple[int,str]:
                return call("admin","POST",publishing+"/versions",publish)

            with ThreadPoolExecutor(max_workers=2) as pool:
                results=sorted(pool.map(submit_version,range(2)))
            assert [code for code,_ in results]==[201,409],results
            original=json.loads(results[0][1])
            version=original["id"]
            assert version in json.loads(call("admin","GET",prompt_path+"/usage")[1])
            location=publishing+"/versions/"+version
            assert call("viewer","GET",location)[0]==404
            sql(f"""
                WITH previous AS (
                  INSERT INTO runs(tenant_id,workflow_version_id,incident_id,strategy,key,body_hash,requested_by)
                  SELECT tenant_id,id,'INC-001','single','pinned','synthetic', (SELECT owner FROM agents WHERE id='{publishing.split('/')[-1]}') FROM workflow_versions
                  WHERE tenant_id=(SELECT tenant_id FROM agent_versions WHERE id='{version}') LIMIT 1
                  RETURNING tenant_id,id)
                INSERT INTO run_agents SELECT tenant_id,id,'{version}' FROM previous;
            """)
            assert call("admin","PUT",publishing,{"expected_revision":1,
                "draft":{**draft,"name":"Changed","tools":["logs"]}})[0]==200
            result,newer=call("admin","POST",publishing+"/versions",
                              {**publish,"prompt_id":second,"expected_revision":2})
            assert result==201
            assert json.loads(call("admin","GET",publishing+"/active")[1])["version_id"]==json.loads(newer)["id"]
            target={"version_id":version}
            assert call("admin","PUT",publishing+"/active",target)[0]==200
            assert json.loads(call("admin","GET",location)[1])==original
            assert call("admin","POST",location+"/disable",{"reason":"review"})[0]==200
            assert call("admin","PUT",publishing+"/active",target)[0]==409
            assert call("admin","GET",publishing+"/active")[0]==404
            assert sql("SELECT v.digest FROM run_agents r JOIN agent_versions v ON r.version_id=v.id")==original["digest"]
            assert sql("SELECT has_table_privilege('forge_app','agent_versions','UPDATE')")=="f"
            print("Concurrent publication, run pin, alias rollback and risk block passed")
            sql("""
                INSERT INTO price_book(tenant_id,provider,model,valid_from,source,currency,input_rate,output_rate)
                SELECT id,'fixture','alpha','2024-01-01 UTC','synthetic','USD',2,6
                FROM organizations WHERE name='Aurora';
                INSERT INTO price_book(tenant_id,provider,model,valid_from,source,currency,input_rate,output_rate)
                SELECT id,'fixture','alpha','2025-01-01 UTC','synthetic','USD',4,12
                FROM organizations WHERE name='Aurora'
            """)
            run("exec","-T","api","python","-c",Path("scripts/check_usage.py").read_text())
            run_id=sql("SELECT id FROM runs WHERE key='pinned'")
            path_usage=f"/runs/{run_id}/usage"
            assert call("viewer","GET",path_usage)[0]==404
            totals=json.loads(call("admin","GET",path_usage)[1])["items"]
            assert sum(Decimal(r["amount"]) for r in totals if r["currency"]=="USD")==Decimal("0.0015")
            assert sum(Decimal(r["amount"]) for r in totals if r["currency"]=="BRL")==Decimal("0.01")
            assert sum(r["attempts"] for r in totals if r["measurement"]=="unavailable")==2
            assert sql("SELECT has_table_privilege('forge_app','usage_entries','UPDATE')")=="f"
            print("Pricing changes, interrupted generation, replay and reconciliation passed")
            sql("UPDATE budgets SET org_limit=0.001,run_limit=0.001,agent_limit=0.001")
            run("exec","-T","api","python","-c",Path("scripts/check_budget.py").read_text())
            sql("UPDATE reservations SET expires_at=now()-interval '1 second' WHERE state='sent'")
            run("exec","-T","api","python","-c","""
from packages.core.runtime import Settings
from packages.storage.scope import local_scope
from packages.storage.budget import reconcile
with local_scope(Settings()) as conn:
    assert reconcile(conn)==1
    assert reconcile(conn)==0
""")
            assert sql("SELECT count(*) FROM reservations WHERE state='pending'")== "1"
            print("Preflight, eight concurrent reservations, pending, orphans and settlement passed")
            spec={"name":"logs","purpose":"Review error codes"}
            assert call("operator","POST","/tools",spec)[0]==403
            status,item=call("admin","POST","/tools",spec)
            assert status==201 and json.loads(item)["version"]==1
            assert json.loads(call("admin","GET","/tools")[1])[0]["scope"]=="evidence:read"
            assert json.loads(call("viewer","GET","/tools")[1])==[]
            active_version=json.loads(newer)["id"]
            agent_node={"name":"review","kind":"agent","tools":["logs"],"version":active_version,
                        "inputs":"evidence","outputs":"diagnosis"}
            base_graph={"nodes":[agent_node],"edges":[],"entry":"review","finish":"review"}
            source={"name":"start","kind":"source","inputs":"evidence","outputs":"evidence"}
            alternate={**base_graph,"entry":"start","nodes":[source,agent_node],
                       "edges":[{"source":"start","target":"review"}]}
            for index,graph in enumerate([base_graph,alternate]):
                code,wf=call("admin","POST","/workflows",{"name":"demo"+str(index),"graph":graph})
                assert code==201,code
                draft_path="/workflows/"+json.loads(wf)["id"]
                code,published=call("admin","POST",draft_path+"/versions",{"expected_revision":1})
                assert code==201,code
                immutable_path=draft_path+"/versions/"+json.loads(published)["id"]
                assert call("viewer","GET",immutable_path)[0]==404
                cases: list[dict[str,object]] = [
                    {"version":str(uuid4())},{"tools":["metrics"]},{"version":version}
                ]
                for expected,patch in enumerate(cases,1):
                    invalid={**base_graph,"nodes":[{**agent_node,**patch}]}
                    assert call("admin","PUT",draft_path,{"expected_revision":expected,
                                "graph":invalid})[0]==200
                    assert call("admin","POST",draft_path+"/versions",
                                {"expected_revision":expected+1})[0]==422
                assert json.loads(call("admin","GET",immutable_path)[1])==json.loads(published)
            tool_workflow=json.loads(published)["id"]
            assert sql(f"SELECT version FROM workflow_tools WHERE workflow_version_id='{tool_workflow}'")=="1"
            status,item=call("admin","POST","/tools",{**spec,"max_bytes":8192})
            assert status==201 and json.loads(item)["version"]==2
            probe="""
import sys
from uuid import UUID
from packages.core.runtime import Settings
from packages.storage.scope import local_scope
from packages.storage.catalog import resolve
with local_scope(Settings()) as conn:
    org=conn.execute("SELECT lab_tenant() AS id").fetchone()["id"]
    try:
        tool=resolve(conn,org,UUID(sys.argv[1]),"logs")
    except PermissionError:
        assert sys.argv[2]=="denied"
    else:
        assert sys.argv[2]=="allowed" and tool.version==1
"""
            run("exec","-T","api","python","-c",probe,tool_workflow,"allowed")
            run("up","-d","--wait","readers")
            other_tool_org=sql("SELECT id FROM organizations WHERE name='Boreal'")
            run("exec","-T","api","python","-c",Path("scripts/check_readers.py").read_text(),tool_workflow,other_tool_org)
            print("Scoped reader, revocation and cross-organization denial passed")
            assert call("admin","POST","/tools/logs/versions/1/revoke",{})[0]==200
            run("exec","-T","api","python","-c",probe,tool_workflow,"denied")
            print("Tool registration, scope, version pin and emergency revocation passed")
            # Give the Boreal fixture its own publishing permission. The foreign
            # agent must still be unavailable even to an authorized publisher.
            boreal_user = sql("SELECT id FROM users WHERE subject='"+users["viewer"]+"'")
            sql(f"UPDATE memberships SET roles=ARRAY['Builder'] WHERE user_id='{boreal_user}'")
            code, wf = call("viewer","POST","/workflows",{"name":"foreign","graph":base_graph})
            assert code == 201, code
            denied = "/workflows/" + json.loads(wf)["id"] + "/versions"
            assert call("viewer","POST",denied,{"expected_revision":1})[0] == 422
            sql(f"UPDATE memberships SET roles=ARRAY['Viewer'] WHERE user_id='{boreal_user}'")
            print("Two workflows, revision stability, tools, disabled and cross-tenant references passed")
            org=sql("SELECT id FROM organizations WHERE name='Aurora'")
            other=sql("SELECT id FROM organizations WHERE name='Boreal'")
            checkpoint=Path("scripts/check_checkpoint.py").read_text()
            for operation in ("start","denied","finish"):
                run("exec","-T","api","python","-c",checkpoint,org,run_id,other,operation)
            sql(f"UPDATE runs SET checkpoint_schema=2 WHERE id='{run_id}'")
            run("exec","-T","api","python","-c",checkpoint,org,run_id,other,"incompatible")
            sql(f"UPDATE runs SET checkpoint_schema=1 WHERE id='{run_id}'")
            print("Process restart, checkpoint scope and version checks passed")
            run("exec","-T","api","python","-c",Path("scripts/check_leases.py").read_text())
            print("Lease expiration, renewal, takeover and stale fence rejection passed")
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
            assert call("operator","GET","/audit")[0] == 403
            sql("""
                BEGIN;
                INSERT INTO member_changes(tenant_id,actor,target,action)
                    SELECT tenant_id,actor,target,'sensitive-prompt-marker' FROM member_changes LIMIT 1;
                DO $$ BEGIN
                    IF (SELECT count(*) FROM audit_log)<>7 THEN RAISE EXCEPTION 'missing audit'; END IF;
                END $$;
                ROLLBACK;
            """)
            assert sql("SELECT count(*) FROM member_changes") == "5"
            assert sql("SELECT count(*) FROM audit_log") == "6"
            assert sql("SELECT has_table_privilege('forge_app','audit_log','UPDATE') OR "
                       "has_table_privilege('forge_app','audit_log','DELETE') OR "
                       "has_table_privilege('forge_app','audit_log','INSERT')") == "f"
            sql("""INSERT INTO member_changes(tenant_id,actor,target,action)
                    SELECT tenant_id,actor,target,'sensitive-prompt-marker' FROM member_changes LIMIT 1""")
            code,history = call("admin","GET","/audit")
            assert code == 200 and len(json.loads(history)["items"]) == 7
            code,export = call("admin","GET","/audit/export")
            assert code == 200 and len(json.loads(export)["items"]) == 7
            for marker in [token, *handles.values(),"sensitive-prompt-marker"]:
                assert marker not in history + export
            for key in ("target","correlation_id","actor","tenant_id"):
                assert key not in export
            print("Atomic audit, protected ledger and redaction passed")
        finally:
            run("down","--volumes")


if __name__ == "__main__":
    main()
