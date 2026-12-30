"""Local queue observation and serialized admission."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel

from packages.core.runtime import Settings
from packages.storage.scope import local_scope, worker_tenant
from packages.storage.usage import Connection


class Capacity(BaseModel):
    pending: int
    running: int
    oldest_seconds: float | None
    estimate_seconds: float | None
    concurrency: int
    backlog: int


def measure(conn: Connection, tenant: UUID) -> Capacity:
    row = conn.execute(
        """
        SELECT count(*) FILTER(WHERE state IN ('queued','retry_wait')) AS pending,
          count(*) FILTER(WHERE state='running') AS running,
          extract(epoch FROM clock_timestamp()-min(created_at)
             FILTER(WHERE state IN ('queued','retry_wait'))) AS oldest_seconds,
          (SELECT avg(seconds) FROM (
             SELECT extract(epoch FROM max(e.occurred_at)-min(e.occurred_at)) AS seconds
             FROM events e WHERE e.tenant_id=%s AND kind IN ('running','succeeded')
             GROUP BY run_id HAVING bool_or(kind='succeeded') AND bool_or(kind='running')
             ORDER BY max(e.occurred_at) DESC LIMIT 50
          ) sample) AS observed
        FROM runs WHERE tenant_id=%s AND state IN ('queued','running','retry_wait')
    """,
        (tenant, tenant),
    ).fetchone()
    quota = conn.execute(
        "SELECT concurrency,backlog FROM scheduling WHERE tenant_id=%s", (tenant,)
    ).fetchone()
    if not row or not quota:
        raise HTTPException(503)
    observed = row.pop("observed")
    ahead = row["pending"] + row["running"]
    estimate = None if observed is None else float(observed) * (ahead // quota["concurrency"])
    return Capacity(**row, **quota, estimate_seconds=estimate)


def admit(conn: Connection, tenant: UUID) -> None:
    row = conn.execute(
        "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,14)) AS ok", (str(tenant),)
    ).fetchone()
    if not row or not row["ok"]:
        raise HTTPException(429)
    from packages.storage.containment import paused
    if paused(conn,tenant,"admission"):
        raise HTTPException(503,headers={"Retry-After":"30"})
    # The lock and the write share this scoped transaction. ETA is display-only.
    current = conn.execute(
        """
        SELECT (SELECT count(*) FROM runs
                WHERE tenant_id=%s AND state IN ('queued','running','retry_wait')) AS active,
               backlog FROM scheduling WHERE tenant_id=%s
        """,
        (tenant, tenant),
    ).fetchone()
    if not current:
        raise HTTPException(503)
    if current["active"] >= current["backlog"]:
        raise HTTPException(429)


@contextmanager
def turn(config: Settings) -> Iterator[None]:
    with local_scope(config) as conn:
        selected = conn.execute("SELECT scheduler_turn() AS org").fetchone()
    token = worker_tenant.set(selected["org"] if selected else None)
    try:
        yield
    finally:
        worker_tenant.reset(token)
