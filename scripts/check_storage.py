"""Exercise lab migration and persistence in an isolated Compose project."""
import hashlib
import json
import os
import secrets
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

from lab import setup
from realm import provision


def verify_baseline(base: str,cookie: str,get: Callable[[str],Any],run: Callable[...,str]) -> None:
    run("up","-d","--wait","worker")
    workflow=get("/api/v1/lab")["workflow_version_id"]
    causes=["schema_mismatch","insufficient_evidence","transient_destination"]
    for n,cause in enumerate(causes,1):
        post=Request(base+"/api/v1/runs",data=json.dumps({"incident_id":f"INC-{n:03}",
                     "strategy":"single","workflow_version_id":workflow}).encode(),
                     headers={"Idempotency-Key":str(n),"Cookie":cookie,
                              "Origin":"http://127.0.0.1:5173","Content-Type":"application/json",
                              "X-CSRF-Token":get("/api/v1/csrf")["token"]})
        with urlopen(post,timeout=30) as response:
            assert response.status==202
            route=response.headers["Location"]
        deadline=monotonic()+90
        while monotonic()<deadline:
            state=get(route)["state"]
            if state=="succeeded":
                break
            assert state not in ("failed","cancelled","expired"),state
            sleep(1)
        else:
            raise RuntimeError("Worker timed out")
        report=get(route+"/report")
        assert report["finding"]==cause and report["mode"]=="simulation"
        assert (report["confidence"]=="unknown")== (n==2)
        assert report["limitations"] and report["next_action"]
        assert bool(report["citations"])==(n!=2)
        usage=get(route+"/usage")["items"]
        assert len(usage)==2 and all(r["measurement"]=="estimated" and r["units"]>0 for r in usage)

    def sql(query: str) -> str:
        return run("exec","-T","db","psql","-XAt","-U","forge","-c",query)

    assert sql("""SELECT count(*) FROM run_agents r JOIN agent_versions v ON r.version_id=v.id
        WHERE length(v.digest)=64 AND v.content->'settings'->>'model'='investigator'""")=="3"
    assert sql("SELECT count(*) FROM usage_entries WHERE model='simulation/rules-v1'")=="6"
    assert sql("SELECT count(*) FROM reservations WHERE state='settled'")=="3"
    assert sql("SELECT count(*) FROM audit_log WHERE action='run.succeeded'")=="3"
    print("Three synthetic cases, abstention, version, usage, reservations and audit passed")
    from datetime import UTC, datetime, timedelta, timezone
    from urllib.parse import urlencode
    now=datetime.now(UTC)
    query=urlencode({"start":(now-timedelta(hours=1)).astimezone(timezone(timedelta(hours=-3))).isoformat(),
                     "end":now.isoformat()})
    counts=get("/api/v1/overview?"+query)
    assert counts["finished"]==counts["succeeded"]==counts["measured"]==counts["total"]==3
    assert counts["queue"]==0 and counts["pending"]==0
    assert counts["tokens"]==int(sql("SELECT sum(quantity) FROM usage_entries"))
    assert counts["p95_ms"] is not None
    listing=get("/api/v1/runs?"+query+"&view=finished&limit=2")
    rest=get("/api/v1/runs?"+query+"&view=finished&cursor="+listing["next_cursor"])
    assert len({r["id"] for r in listing["items"]+rest["items"]})==3
    past=get("/api/v1/overview?start=2000-01-01T00:00:00Z&end=2000-01-02T00:00:00Z")
    assert past["total"]==0 and past["tokens"] is None and past["p95_ms"] is None
    print("Independent totals, timezone conversion, empty windows and filtered pagination passed")
    replay = Request(base+route+"/replay", data=b"{}", headers={
        "Idempotency-Key":"repeat", "Cookie":cookie, "Content-Type":"application/json",
        "Origin":"http://127.0.0.1:5173", "X-CSRF-Token":get("/api/v1/csrf")["token"]})
    children = set()
    for _ in range(2):
        with urlopen(replay, timeout=30) as response:
            assert response.status == 202 and response.headers["Location"] != route
            children.add(response.headers["Location"])
    assert len(children) == 1
    assert sql("""SELECT count(*) FROM runs c JOIN run_agents a ON a.run_id=c.id
        JOIN run_agents p ON p.run_id=c.parent_id AND p.version_id=a.version_id
        WHERE c.id<>c.parent_id""") == "1"
    child = children.pop()
    deadline = monotonic()+90
    while monotonic() < deadline and get(child)["state"] != "succeeded":
        sleep(1)
    assert get(child+"/report") == get(route+"/report")
    print("Idempotent child replay with pinned version and independent result passed")
    post=Request(base+"/api/v1/runs",data=json.dumps({"incident_id":"INC-001",
        "strategy":"multi","workflow_version_id":workflow}).encode(),
        headers={"Idempotency-Key":"team","Cookie":cookie,"Origin":"http://127.0.0.1:5173",
                 "Content-Type":"application/json","X-CSRF-Token":get("/api/v1/csrf")["token"]})
    with urlopen(post,timeout=30) as response:
        assert response.status==202
        team=response.headers["Location"]
    deadline=monotonic()+90
    while monotonic()<deadline and get(team)["state"]!="succeeded":
        assert get(team)["state"]!="failed"
        sleep(1)
    assert get(team+"/report")["finding"]=="schema_mismatch"
    details=get(team+"/usage")["items"]
    assert len(details)==6 and {row["step"] for row in details}=={"metrics","logs","reporter"}
    assert sql("""SELECT count(DISTINCT step) FROM usage_entries e JOIN runs r
        ON e.run_id=r.id WHERE r.strategy='multi'""")=="3"
    print("Parallel team execution, citation review and usage per branch passed")
    run("stop","worker")

    def admit_control(n: int) -> str:
        request=Request(base+"/api/v1/runs",data=json.dumps({"incident_id":"INC-001",
            "strategy":"single","workflow_version_id":workflow}).encode(),
            headers={"Idempotency-Key":f"controlled-{n}","Cookie":cookie,"Origin":"http://127.0.0.1:5173",
                     "Content-Type":"application/json","X-CSRF-Token":get("/api/v1/csrf")["token"]})
        with urlopen(request,timeout=30) as response:
            return str(UUID(json.load(response)["id"]))

    ids=[admit_control(i) for i in range(5)]
    sql(f"UPDATE run_controls SET deadline=now()-interval '1 second' WHERE run_id='{ids[0]}'")
    run("exec","-T","api","python","-c",Path("scripts/check_controls.py").read_text(),*ids[:4])
    trace="/api/v1/runs/"+ids[-1]
    cancel=Request(base+trace+"/cancel",data=b"{}",headers={
        "Idempotency-Key":"stop","Cookie":cookie,"Origin":"http://127.0.0.1:5173",
        "Content-Type":"application/json","X-CSRF-Token":get("/api/v1/csrf")["token"]})
    with ThreadPoolExecutor(max_workers=2) as pool:
        processing=pool.submit(run,"exec","-T","api","python","-c","""
from apps.worker.investigation import consume
from packages.core.runtime import Settings
from packages.storage.leases import LostLease
from uuid import UUID
import sys
try:
    consume(Settings(),UUID(sys.argv[1]),1)
except LostLease:
    pass
""",ids[-1])
        try:
            with urlopen(cancel,timeout=30) as response:
                assert response.status==202
        except HTTPError as err:
            assert err.code==409
        processing.result(timeout=100)
    assert get(trace)["state"] in ("cancelled","succeeded")
    assert sql(f"""SELECT count(*) FROM events WHERE run_id='{ids[-1]}'
        AND kind IN ('cancelled','succeeded')""")=="1"
    assert sql("SELECT count(*) FROM reservations WHERE state!='settled'")=="0"
    print("Queue expiration, cancellation race, permanent failure, capacity and timeouts passed")
    sql("""UPDATE scheduling SET backlog=3,concurrency=1 WHERE tenant_id=lab_tenant()""")
    accepted=[admit_control(n) for n in (21,22,23)]
    try:
        admit_control(24)
    except HTTPError as exc:
        assert exc.code==429
    else:
        raise AssertionError("Tenant overload accepted")
    status=get("/api/v1/queue")
    assert status["pending"]==3 and status["oldest_seconds"]>=0 and status["estimate_seconds"] is not None
    req=Request(base+"/api/v1/runs/"+accepted[0]+"/cancel",data=b"{}",headers={
        "Idempotency-Key":"stop-capacity","Cookie":cookie,"Origin":"http://127.0.0.1:5173",
        "Content-Type":"application/json","X-CSRF-Token":get("/api/v1/csrf")["token"]})
    with urlopen(req,timeout=30) as response:
        assert response.status==202
    accepted.append(admit_control(24))
    sql("""INSERT INTO workflow_versions(tenant_id,name,revision)
        SELECT id,'lab',1 FROM organizations WHERE name='Boreal';
        INSERT INTO incidents(tenant_id,incident_id,title,observed_at,seed,sources)
        SELECT id,'INC-021','Boreal fixture',now(),17,'[]' FROM organizations WHERE name='Boreal';
        INSERT INTO runs(tenant_id,workflow_version_id,incident_id,strategy,key,body_hash,requested_by)
        SELECT w.tenant_id,w.id,'INC-021','single','boreal','fixture',u.id FROM workflow_versions w
        JOIN organizations o ON w.tenant_id=o.id AND o.name='Boreal'
        CROSS JOIN users u WHERE u.subject='owner-boreal' AND w.name='lab';
        INSERT INTO events(tenant_id,run_id,sequence,kind)
        SELECT tenant_id,id,1,'queued' FROM runs WHERE key='boreal'""")
    run("run","--rm","migrate","python","-c","""
from packages.core.runtime import Settings
from packages.storage.lab import connect
from packages.storage.baseline import seed_baseline
with connect(Settings()) as conn:
    row=conn.execute("SELECT tenant_id,workflow_version_id FROM runs WHERE key='boreal'").fetchone()
    seed_baseline(conn,row['tenant_id'],row['workflow_version_id'])
    conn.execute('''INSERT INTO run_agents(tenant_id,run_id,version_id)
        SELECT r.tenant_id,r.id,b.version_id FROM runs r JOIN baseline_versions b
        ON r.tenant_id=b.tenant_id AND r.workflow_version_id=b.workflow_id WHERE r.key='boreal' ''')
""")
    run("exec","-T","api","python","-c","""
from apps.worker.investigation import tick
from packages.core.runtime import Settings
for _ in range(2):
    assert tick(Settings())
""")
    assert sql("SELECT state FROM runs WHERE key='boreal'")=="succeeded"
    assert get("/api/v1/queue")["pending"]==2
    run("up","-d","--wait","--scale","worker=2","worker")
    deadline=monotonic()+120
    while monotonic()<deadline:
        if all(get("/api/v1/runs/"+run_id)["state"]=="succeeded" for run_id in accepted[1:]):
            break
        sleep(1)
    else:
        raise AssertionError("Accepted work was lost")
    assert sql("""SELECT max(used) FROM (
        SELECT sum(CASE WHEN kind='running' THEN 1 ELSE -1 END)
          OVER (ORDER BY occurred_at,sequence) AS used FROM events
          WHERE tenant_id=lab_tenant() AND kind IN ('running','succeeded')
          AND run_id IN (SELECT id FROM runs WHERE state='succeeded')
    ) samples""")=="1"
    run("stop","worker")
    sql("UPDATE scheduling SET backlog=20,concurrency=2")
    print("Tenant overload, slot recycling, fair turns and bounded concurrency passed")
    run("up","-d","--wait","--scale","api=2","api")
    replica="http://"+run("port","--index","2","api","8100")
    assert replica!=base

    def subscribe(url: str,route: str,cursor: int=0) -> Any:
        return urlopen(Request(url+route+"/stream",headers={"Cookie":cookie,
                       "Last-Event-ID":str(cursor)}),timeout=30)

    with subscribe(base,team) as stream:
        assert stream.headers.get_content_type()=="text/event-stream"
        first=[]
        for line in stream:
            if line.startswith(b"id:"):
                first.append(int(line[3:]))
                if len(first)==2:
                    break
    assert first==[1,2]
    with subscribe(replica,team,2) as stream:
        tail=[int(line[3:]) for line in stream if line.startswith(b"id:")]
    assert first+tail==[r["sequence"] for r in get(team+"/events")["items"]]
    sql(f"DELETE FROM events WHERE run_id='{UUID(team.rsplit('/',1)[1])}' AND sequence=1")
    try:
        subscribe(replica,team)
    except HTTPError as err:
        assert err.code==410
    else:
        raise AssertionError("Cursor outside retention")
    assert get(team+"/report/export?format=json")==get(team+"/report")
    with urlopen(Request(base+team+"/report/export?format=md",headers={"Cookie":cookie}),timeout=10) as result:
        assert b"deploy-17" in result.read()
    sql("INSERT INTO revoked_sources VALUES(lab_tenant(),'INC-001','deploy-17',now())")
    for suffix in ("/report","/report/export?format=md"):
        try:
            get(team+suffix)
        except HTTPError as err:
            assert err.code==409
        else:
            raise AssertionError("A revoked citation escaped into the report")
    print("JSON, Markdown and withdrawal of a required source passed")
    live=admit_control(9)
    with subscribe(replica,f"/api/v1/runs/{live}") as stream:
        assert stream.readline().startswith(b"id: 1")
        sql(f"""UPDATE memberships SET status='disabled' WHERE user_id=(
            SELECT requested_by FROM runs WHERE id='{live}')""")
        assert b"event: closed" in stream.read()
    for suffix in ("/report","/report/export?format=md","/report/export?format=json"):
        try:
            get(team+suffix)
        except HTTPError as error:
            assert error.code==403
        else:
            raise AssertionError("Revoked access to incident exports")
    print("Two API replicas, reconnection, expired cursor and revocation on an open stream passed")


def main(baseline: bool=False,runtime: bool=False,approval: bool=False,tracing:bool=False,metrics:bool=False,boards:bool=False,alerts:bool=False,agentops:bool=False,retention:bool=False,migrations:bool=False,recovery:bool=False,load_stage:str='',chaos:bool=False,rotation:bool=False) -> None:
    project = "af-db-" + secrets.token_hex(6)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "lab.env"
        setup(path)
        env = {k: v for k, v in os.environ.items() if k not in {"DB_PASSWORD", "QUEUE_PASSWORD", "APP_PASSWORD"}}
        realm = Path(folder)/"forge-realm.json"
        provision(realm)
        env.update(LAB_API_PORT="0",REALM_PATH=realm.as_posix())
        cookie = "af_session="+secrets.token_urlsafe(48)

        if agentops:
            tracing=alerts=True
        if boards:
            metrics=True
            password=secrets.token_urlsafe(36)
            secret=Path(folder)/"grafana.txt"
            secret.write_text(password,encoding="ascii")
            env["GRAFANA_LAB_FILE"]=secret.as_posix()

        def run(*args: str) -> str:
            result = subprocess.run(["docker", "compose", "-p", project, "-f", "compose.yaml","-f","ops/identity.yaml",
                                     *(["-f","ops/tracing.yaml"] if tracing else []),
                                     *(["-f","ops/metrics.yaml"] if metrics or alerts else []),
                                     *(["-f","ops/alerts.yaml"] if alerts else []),
                                     *(["-f","ops/dashboards.yaml"] if boards else []),
                                     "--env-file", str(path), *args], env=env, check=True,
                                    stdout=subprocess.PIPE, text=True)
            return result.stdout.strip()

        def get(route: str) -> Any:
            with urlopen(Request(base + route,headers={"Cookie":cookie}), timeout=10) as response:
                return json.load(response)

        try:
            run("build", "api")
            run("up", "-d", "--wait", "db", "queue")
            if migrations:
                from check_migrations import exercise
                exercise(run,json.loads(realm.read_text())["users"][0]["id"])
                return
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
            assert run("exec","-T","db","psql","-U","forge","-Atc",
                       "SELECT count(*) FROM retention_policies") == "2"
            base = "http://" + run("port", "api", "8100")
            account=json.loads(realm.read_text())["users"][0]["id"]
            digest=hashlib.sha256(cookie.split("=",1)[1].encode()).hexdigest()
            run("exec","-T","db","psql","-U","forge","-c",f"""
                INSERT INTO web_sessions(id,issuer,subject)
                VALUES ('{digest}','http://127.0.0.1:18180/realms/forge','{account}')
            """)
            if boards:
                from check_dashboards import verify_boards
                verify_boards(base,cookie,get,run,password)
                return
            if rotation:
                from check_rotation import verify_rotation
                verify_rotation(base,cookie,get,run,path)
                return
            if chaos:
                from check_chaos import exercise as chaos_test
                chaos_test(base,cookie,get,run,project)
                return
            if load_stage:
                from check_load import verify_load
                verify_load(base,get,run,load_stage)
                return
            if retention:
                from check_retention import verify_retention
                verify_retention(base,cookie,get,run)
                return
            if agentops:
                from check_trace import verify_trace
                verify_trace(base,cookie,get,run,agentops=True)
                return
            if alerts:
                from check_alerts import verify_notifications
                verify_notifications(run)
                return
            if metrics:
                from check_metrics import verify_metrics
                verify_metrics(base,cookie,get,run)
                return
            if tracing:
                from check_trace import verify_trace
                verify_trace(base,cookie,get,run)
                return
            if approval:
                from check_approval import verify_approvals
                verify_approvals(base,cookie,run,recovery=recovery)
                return
            if runtime:
                from check_runtime import verify_runtime
                verify_runtime(base,cookie,get,run)
                return
            if baseline:
                verify_baseline(base,cookie,get,run)
                return
            discovery = get("/api/v1/lab")
            assert len(discovery["incidents"]) == 3
            case = get("/api/v1/incidents/INC-001")
            assert case["incident_id"] == "INC-001"
            payload = {"incident_id": case["incident_id"], "strategy": "single",
                       "workflow_version_id": discovery["workflow_version_id"]}
            request = Request(base + "/api/v1/runs", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json", "Idempotency-Key": "abc",
                                       "Cookie":cookie,"Origin":"http://127.0.0.1:5173",
                                       "X-CSRF-Token":get("/api/v1/csrf")["token"]})
            def admit(_: int) -> tuple[str,dict[str,Any]]:
                req = Request(request.full_url, data=request.data,headers=dict(request.headers))
                with urlopen(req, timeout=90) as response:
                    assert response.status == 202
                    return response.headers["Location"], json.load(response)

            with ThreadPoolExecutor(max_workers=20) as pool:
                results = list(pool.map(admit,range(20)))
            location, snapshot = results[0]
            assert all(item == results[0] for item in results)
            assert run("exec","-T","db","psql","-U","forge","-Atc","SELECT count(*) FROM runs") == "1"
            other = Request(request.full_url,data=json.dumps({**payload,"strategy":"multi"}).encode(),
                            headers=dict(request.headers))
            try:
                urlopen(other,timeout=20)
            except HTTPError as exc:
                assert exc.code == 409
            else:
                raise AssertionError("Mismatched reuse")
            print("20 admissions, one run and conflict passed")
            assert location == "/api/v1/runs/" + snapshot["id"]
            run("restart", "api")
            run("up", "-d", "--wait", "api")
            base = "http://" + run("port", "api", "8100")
            request = Request(base+"/api/v1/runs",data=request.data,headers=dict(request.headers))
            request.add_header("X-CSRF-Token",get("/api/v1/csrf")["token"])
            assert admit(21) == results[0]
            assert get(location) == snapshot
            assert get("/api/v1/incidents/INC-001") == case
            print("Migration, double seed, admission and API restart passed")
            assert run("exec","-T","db","psql","-U","forge","-Atc",
                       "SELECT count(*) FROM outbox WHERE sent_at IS NULL")=="1"
            run("stop","queue")
            run("exec","-T","api","python","-c","""
from apps.worker.investigation import tick
from packages.core.runtime import Settings
assert not tick(Settings())
""")
            run("up","-d","--wait","queue")
            run("exec","-T","api","python","-c","""
from apps.worker.delivery import publish
from packages.core.runtime import Settings
from redis import Redis
config=Settings()
def crash():
    raise InterruptedError
with Redis.from_url(config.redis_url.get_secret_value()) as queue:
    try:
        publish(config,queue,crash)
    except InterruptedError:
        pass
    else:
        raise RuntimeError('Failed to simulate crash')
    assert publish(config,queue)==1
""")
            run("exec", "-T", "db", "psql", "-U", "forge", "-c", f"""
                UPDATE memberships SET status='disabled' WHERE user_id IN
                (SELECT id FROM users WHERE subject='{account}')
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
            run("exec","-T","api","python","-c","""
from apps.worker.investigation import tick
from packages.core.runtime import Settings
assert tick(Settings())
""")
            assert run("exec","-T","db","psql","-U","forge","-Atc",
                       "SELECT count(*) FROM events WHERE kind='permission_revoked'")=="1"
            assert run("exec","-T","db","psql","-U","forge","-Atc",
                       "SELECT count(*) FROM outbox WHERE complete_at IS NOT NULL")=="1"
            print("Outbox, broker recovery, post-send crash and duplicate delivery passed")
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
            local = run("exec","-T","db","psql","-U","forge","-Atc",
                        f"SELECT id FROM users WHERE subject='{account}'")
            run("exec","-T","db","psql","-U","forge","-c",
                "UPDATE memberships SET status='active' WHERE status='disabled'")
            key = f"quota:{ids[0]}:{local}:0"
            run("exec","-T","queue","redis-cli","set",key,"300","EX","60")
            try:
                get(location)
            except HTTPError as err:
                assert err.code == 429 and err.headers["Retry-After"] == "60"
            else:
                raise AssertionError("Missing quota")
            run("stop","queue")
            try:
                urlopen(request,timeout=30)
            except HTTPError as err:
                assert err.code == 503
            else:
                raise AssertionError("Sensitive work accepted during Redis outage")
            print("Rate limits and Redis outage passed")
        finally:
            run("down", "--volumes")


if __name__ == "__main__":
    main()
