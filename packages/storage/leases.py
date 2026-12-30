"""Atomic ownership. Renewals and final writes require the same owner and fence."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import dataclass
from threading import Event, Thread
from uuid import UUID

import psycopg

from packages.core.runtime import Settings
from packages.storage.scope import local_scope
from packages.storage.usage import Connection


class LostLease(RuntimeError):
    pass


@dataclass(frozen=True)
class Lease:
    run: UUID
    owner: UUID
    fence: int
    ttl: int

    def params(self) -> tuple[UUID, UUID, int]:
        return (self.run, self.owner, self.fence)

    def renew(self, conn: Connection) -> None:
        if not conn.execute(
            """
            UPDATE worker_leases SET expires_at=clock_timestamp()+make_interval(secs=>%s),
                heartbeat_at=clock_timestamp()
            WHERE run_id=%s AND owner=%s AND fence=%s AND expires_at>clock_timestamp()
        """,
            (self.ttl, *self.params()),
        ).rowcount:
            raise LostLease

    def finish(self, conn: Connection) -> None:
        if not conn.execute(
            """
            UPDATE worker_leases SET expires_at=clock_timestamp()
            WHERE run_id=%s AND owner=%s AND fence=%s AND expires_at>clock_timestamp()
        """,
            self.params(),
        ).rowcount:
            raise LostLease


def acquire(conn: Connection, run: UUID, owner: UUID, ttl: int = 30) -> Lease | None:
    if not 1 <= ttl <= 90:
        raise ValueError("Unsupported lease duration")
    row = conn.execute(
        """
        INSERT INTO worker_leases AS l(tenant_id,run_id,owner,fence,heartbeat_at,expires_at)
        SELECT tenant_id,id,%s,1,clock_timestamp(),clock_timestamp()+make_interval(secs=>%s)
        FROM runs WHERE id=%s AND state IN ('queued','running')
        ON CONFLICT (tenant_id,run_id) DO UPDATE SET
            owner=EXCLUDED.owner,fence=l.fence+1,attempts=l.attempts+1,
            heartbeat_at=EXCLUDED.heartbeat_at,expires_at=EXCLUDED.expires_at
        WHERE l.expires_at<=clock_timestamp() AND l.attempts<5
        RETURNING fence
    """,
        (owner, ttl, run),
    ).fetchone()
    return Lease(run, owner, row["fence"], ttl) if row else None


@contextmanager
def heartbeat(config: Settings, lease: Lease) -> Iterator[None]:
    stop = Event()
    lost = Event()

    def pulse() -> None:
        while not stop.wait(lease.ttl / 3):
            try:
                with local_scope(config) as conn:
                    lease.renew(conn)
            except (LostLease, psycopg.Error):
                lost.set()
                return

    context=copy_context()
    thread = Thread(target=context.run,args=(pulse,), daemon=True)
    thread.start()
    try:
        yield
        if lost.is_set():
            raise LostLease
    finally:
        stop.set()
        thread.join(timeout=5)
