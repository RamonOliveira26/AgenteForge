"""Exercise actual contention using the application database role."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from packages.core.runtime import Settings
from packages.models.base import GenerationError, Usage
from packages.storage.budget import cancel, dispatch, reconcile, reserve, settle
from packages.storage.scope import local_scope
from packages.storage.usage import lookup


def check() -> None:
    config = Settings()
    with local_scope(config) as conn:
        fixture = conn.execute("""
            SELECT r.tenant_id,r.id,v.agent_id FROM runs r JOIN run_agents p ON p.run_id=r.id
            JOIN agent_versions v ON v.id=p.version_id WHERE r.key='pinned'
        """).fetchone()
        assert fixture
        org, run, agent = fixture.values()
        price = lookup(conn, "fixture", "alpha", datetime(2024, 2, 1, tzinfo=UTC))
        assert price
        source = price.id
        try:
            reserve(conn, org, run, agent, uuid4(), 100, 50, paid=True)
        except GenerationError:
            pass
        else:
            raise AssertionError("Unpriced admission")

    def contend(_: int) -> UUID | None:
        attempt = uuid4()
        try:
            with local_scope(config) as session:
                reserve(session, org, run, agent, attempt, 100, 50, paid=True, price_id=source)
            return attempt
        except GenerationError:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        winners = [a for a in pool.map(contend, range(8)) if a]
    assert len(winners) == 2
    with local_scope(config) as conn:
        dispatch(conn, winners[0])
        settle(conn, winners[0], None)
        cancel(conn, winners[1])
    third = contend(1)
    assert third and contend(2) is None
    with local_scope(config) as conn:
        settle(conn, winners[0], Usage(50, 25))
        dispatch(conn, third)
        assert reconcile(conn) == 0
        row = conn.execute("SELECT sum(actual) AS n FROM reservations").fetchone()
        assert row and row["n"] == Decimal("0.00025")


if __name__ == "__main__":
    check()
