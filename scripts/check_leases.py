"""Database time and identity are authoritative even when a paused worker wakes up."""

from threading import Event, Thread
from time import monotonic, sleep
from uuid import uuid4

from psycopg.errors import InsufficientPrivilege

from packages.core.runtime import Settings
from packages.storage.leases import LostLease, acquire
from packages.storage.scope import local_scope


def main() -> None:
    config = Settings()
    with local_scope(config) as conn:
        row = conn.execute("SELECT id FROM runs WHERE key='pinned'").fetchone()
        assert row
        run = row["id"]
        old = acquire(conn, run, uuid4(), 1)
        assert old
        old.renew(conn)
        assert not acquire(conn, run, uuid4())
    release = Event()
    paused = Event()
    outcomes: list[str] = []

    def stalled() -> None:
        paused.set()
        if not release.wait(120):
            return
        try:
            with local_scope(config) as conn:
                conn.execute(
                    """
                    INSERT INTO events(tenant_id,run_id,sequence,kind)
                    SELECT tenant_id,id,777,'lease_result' FROM runs WHERE id=%s
                """,
                    (run,),
                )
                assert old
                old.finish(conn)
        except LostLease:
            outcomes.append("rejected")

    task = Thread(target=stalled, daemon=True)
    task.start()
    assert paused.wait(5)
    started = monotonic()
    sleep(1.1)
    with local_scope(config) as conn:
        current = acquire(conn, run, uuid4())
        assert current and current.fence > old.fence
        assert monotonic() - started < 120
    try:
        with local_scope(config) as conn:
            conn.execute("SELECT set_config('agentforge.lease',%s,true)", (f"{old.owner}:{old.fence}",))
            conn.execute("UPDATE forge_checkpoint.checkpoints SET checkpoint=checkpoint")
    except InsufficientPrivilege:
        pass
    else:
        raise AssertionError("Stale checkpoint update allowed")
    with local_scope(config) as conn:
        for attempt in (old.renew, old.finish):
            try:
                attempt(conn)
            except LostLease:
                continue
            raise AssertionError("Stale owner admitted")
        conn.execute(
            """
            INSERT INTO events(tenant_id,run_id,sequence,kind)
            SELECT tenant_id,id,778,'lease_result' FROM runs WHERE id=%s
        """,
            (run,),
        )
        current.finish(conn)
    release.set()
    task.join(30)
    assert outcomes == ["rejected"]
    with local_scope(config) as conn:
        count = conn.execute(
            "SELECT count(*) AS total FROM events WHERE run_id=%s AND kind='lease_result'", (run,)
        ).fetchone()
        assert count and count["total"] == 1
    # Controlled expiry without waiting on a long wall-clock lease.
    with local_scope(config) as conn:
        third = acquire(conn, run, uuid4(), 90)
        assert third and third.fence == current.fence + 1
        conn.execute(
            "UPDATE worker_leases SET expires_at=clock_timestamp()-interval '1 second' WHERE run_id=%s",
            (run,),
        )
        fourth = acquire(conn, run, uuid4(), 90)
        assert fourth and fourth.fence == third.fence + 1
        try:
            third.finish(conn)
        except LostLease:
            pass
        else:
            raise AssertionError("Expired fence accepted")
        fourth.finish(conn)


if __name__ == "__main__":
    main()
