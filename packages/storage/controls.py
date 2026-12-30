from datetime import UTC, datetime
from threading import Event
from time import monotonic
from uuid import UUID

from packages.core.limits import Limits
from packages.core.runtime import Settings
from packages.models.base import GenerationError
from packages.storage.scope import local_scope
from packages.storage.usage import Connection


class Cancellation(Event):
    def __init__(self, config: Settings, key: tuple[UUID, UUID]) -> None:
        super().__init__()
        self.config = config
        self.key = key
        self.next_poll = 0.0

    def is_set(self) -> bool:
        if not super().is_set() and monotonic() >= self.next_poll:
            self.next_poll = monotonic() + 0.5
            with local_scope(self.config) as conn:
                row = conn.execute(
                    "SELECT cancelled FROM run_controls WHERE tenant_id=%s AND run_id=%s", self.key
                ).fetchone()
                if not row or row["cancelled"]:
                    self.set()
        return super().is_set()


def charge(
    conn: Connection, key: tuple[UUID, UUID], tokens: int, hops: int, limits: Limits
) -> None:
    if not conn.execute(
        """
        UPDATE run_controls SET tokens=tokens+%s,hops=hops+%s,calls=calls+1
        WHERE tenant_id=%s AND run_id=%s AND cancelled=false AND deadline>clock_timestamp()
        AND tokens+%s<=%s AND hops+%s<=%s AND calls<%s
    """,
        (tokens, hops, *key, tokens, limits.token_limit, hops, limits.hops, limits.calls),
    ).rowcount:
        raise GenerationError("policy")


def limits_for(conn: Connection, key: tuple[UUID, UUID]) -> Limits:
    row = conn.execute(
        """
        SELECT deadline,cancelled FROM run_controls WHERE tenant_id=%s AND run_id=%s
    """,
        key,
    ).fetchone()
    if not row or row["cancelled"]:
        raise GenerationError("cancelled")
    limits = Limits(row["deadline"])
    if not limits.remaining(datetime.now(UTC)):
        raise GenerationError("timeout")
    return limits


def awaken(config: Settings) -> None:
    with local_scope(config) as conn:
        jobs = conn.execute("""
            SELECT r.id,r.tenant_id,r.version FROM runs r JOIN run_controls c
            ON r.id=c.run_id AND r.tenant_id=c.tenant_id
            WHERE r.state='retry_wait' AND c.wake_at<=clock_timestamp() AND NOT c.cancelled
            ORDER BY c.wake_at LIMIT 16 FOR NO KEY UPDATE OF r SKIP LOCKED
        """).fetchall()
        for row in jobs:
            key = (row["tenant_id"], row["id"])
            if conn.execute(
                """
                UPDATE runs SET state='queued',version=version+1
                WHERE tenant_id=%s AND id=%s AND version=%s AND state='retry_wait'
            """,
                (*key, row["version"]),
            ).rowcount:
                conn.execute(
                    """
                    INSERT INTO events (tenant_id,run_id,sequence,kind)
                    SELECT %s,%s,coalesce(max(sequence),0)+1,'queued' FROM events
                    WHERE tenant_id=%s AND run_id=%s
                """,
                    (*key, *key),
                )
