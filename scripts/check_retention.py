"""All maintenance runs inside a fresh random project with an ephemeral filesystem."""

import json
from collections.abc import Callable
from time import monotonic, sleep
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

PROBE = r"""
import os
from pathlib import Path
from uuid import UUID,uuid4
from datetime import datetime, UTC, timedelta
import psycopg
from psycopg.rows import dict_row
from packages.storage.retention import batch,sweep
import sys
ids={UUID(x) for x in sys.argv[1:]}
assert len(ids)==2
with psycopg.connect(os.environ["AF_DATABASE_URL"],autocommit=True,row_factory=dict_row) as c:
    def count(table):
        from psycopg import sql
        return c.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(*table.split(".")))).fetchone()["n"]
    assert count("runs")==2
    org=c.execute("SELECT id FROM organizations WHERE name='Aurora'").fetchone()["id"]
    def member(role):
        return c.execute("SELECT user_id FROM memberships WHERE tenant_id=%s AND %s=ANY(roles) LIMIT 1",(org,role)).fetchone()["user_id"]
    owner=member('Admin')
    stamp=datetime.now(UTC)
    later=stamp+timedelta(days=31)
    before=count("audit_log")
    assert count("forge_checkpoint.checkpoints")>0
    assert not batch(c,org,owner,at=stamp)
    assert not batch(c,org,owner,at=stamp+timedelta(days=29))
    assert set(batch(c,org,owner,at=later))==ids and count("runs")==2
    for hold,actor in [(True,owner),(False,member('Operator'))]:
        c.execute("UPDATE retention_policies SET hold=%s WHERE tenant_id=%s",(hold,org))
        try:
            batch(c,org,actor,at=later,apply=True)
        except PermissionError:
            pass
        else:
            raise AssertionError("Retention guard")
    root=Path("/tmp/objects")
    (root/str(org)).mkdir(parents=True)
    for kind in ("copy","file","cache","index"):
        ref=uuid4()
        c.execute("INSERT INTO retained_objects(tenant_id,id,kind,expires_at) VALUES(%s,%s,%s,%s)",(org,ref,kind,stamp+timedelta(days=60)))
        (root/str(org)/str(ref)).write_bytes(b"synthetic")
        for run in ids:
            c.execute("INSERT INTO retained_refs VALUES(%s,%s,%s)",(org,run,ref))
    assert len(batch(c,org,owner,at=later,apply=True,limit=1))==1
    assert count("runs")==1 and count("retained_refs")==4
    assert sweep(c,org,owner,root,apply=True)==0
    assert len(batch(c,org,owner,at=later,apply=True))==1
    assert sweep(c,org,owner,root)==4
    assert sweep(c,org,owner,root,apply=True)==4
    assert not any((root/str(org)).iterdir()) and count("retained_objects")==0
    assert sweep(c,org,owner,root,apply=True)==0
    assert not batch(c,org,owner,at=later,apply=True)
    assert count("deletion_log")==2 and count("audit_log")==before
    for t in ("runs","events","mutations","usage_entries","reservations","forge_checkpoint.checkpoints","forge_checkpoint.checkpoint_writes","forge_checkpoint.checkpoint_blobs"):
        assert count(t)==0,t
    c.execute("REINDEX TABLE runs")
    assert count("runs")==0 and count("incidents")==3
    try:
        c.execute("INSERT INTO runs(tenant_id,id) VALUES(%s,%s)",(org,next(iter(ids))))
    except psycopg.errors.RaiseException as exc:
        assert "Erased run" in str(exc)
    else:
        raise AssertionError("Tombstone ignored")
    batch(c,org,owner,at=stamp+timedelta(days=366),apply=True)
    assert count("audit_log")==0
print("Tenant scope, time, hold, audit, checkpoints, shared copies, retry and reindex passed")
"""


def verify_retention(
    base: str, cookie: str, get: Callable[[str], Any], run: Callable[..., str]
) -> None:
    run("up", "-d", "--wait", "worker")
    workflow = get("/api/v1/lab")["workflow_version_id"]
    ids = []
    for strategy in ("multi", "single"):
        payload = json.dumps(
            {"strategy": strategy, "incident_id": "INC-001", "workflow_version_id": workflow}
        ).encode()
        post = Request(
            base + "/api/v1/runs",
            data=payload,
            headers={
                "Cookie": cookie,
                "Origin": "http://127.0.0.1:5173",
                "Content-Type": "application/json",
                "X-CSRF-Token": get("/api/v1/csrf")["token"],
                "Idempotency-Key": "retention-" + strategy,
            },
        )
        with urlopen(post, timeout=30) as response:
            identifier = str(UUID(json.load(response)["id"]))
        ids.append(identifier)
        deadline = monotonic() + 100
        while get("/api/v1/runs/" + identifier)["state"] != "succeeded":
            if monotonic() > deadline:
                raise TimeoutError("Retention fixture")
            sleep(1)
    run("stop", "worker")
    print(run("run", "-T", "--rm", "migrate", "python", "-c", PROBE, *ids))
    for route in [
        "/api/v1/runs/" + ids[0],
        "/api/v1/compare/export?left=" + ids[0] + "&right=" + ids[1],
    ]:
        try:
            get(route)
        except HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("Deleted data returned")
    print("Report and export removal passed")


if __name__ == "__main__":
    from check_storage import main

    main(retention=True)
