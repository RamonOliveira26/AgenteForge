"""Run inside the disposable API container using the restricted role."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from packages.core.runtime import Settings
from packages.models.base import Usage
from packages.storage.scope import local_scope
from packages.storage.usage import lookup, record


def verify_usage() -> None:
    with local_scope(Settings()) as conn:
        fixture = conn.execute("SELECT tenant_id,id FROM runs WHERE key='pinned'").fetchone()
        assert fixture
        org, run = fixture["tenant_id"], fixture["id"]
        old = lookup(conn, "fixture", "alpha", datetime(2024, 1, 1, tzinfo=UTC))
        new = lookup(conn, "fixture", "alpha", datetime(2025, 1, 1, tzinfo=UTC))
        assert old and new and old.id != new.id
        assert lookup(conn, "unknown", "unknown", datetime.now(UTC)) is None
        identifier = uuid4()
        for _ in range(2):
            record(conn, org, run, "review", "fixture", "alpha", identifier, Usage(100, 50), old)
        record(conn, org, run, "review", "fixture", "alpha", uuid4(), Usage(100, 50), new)
        record(conn, org, run, "review", "fixture", "alpha", uuid4(), None, new)
        record(
            conn,
            org,
            run,
            "summary",
            "lab",
            "rules",
            uuid4(),
            Usage(30, 30, True),
            None,
            (Decimal("0.01"), "BRL"),
        )
        try:
            record(conn, org, run, "review", "fixture", "alpha", identifier, Usage(900, 50), old)
        except ValueError:
            pass
        else:
            raise AssertionError("Usage collision accepted")
        row = conn.execute("SELECT count(*) AS n FROM usage_entries").fetchone()
        assert row and row["n"] == 9


if __name__ == "__main__":
    verify_usage()
