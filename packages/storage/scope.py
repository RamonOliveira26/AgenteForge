"""Scope is set only for the transaction, including when a pooled connection is reused."""
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import psycopg

from packages.core.runtime import Settings
from packages.storage.lab import connect


def bind(conn: psycopg.Connection[dict[str, Any]], tenant_id: UUID) -> None:
    if conn.autocommit and conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE:
        raise ValueError("An open transaction is required")
    conn.execute("SELECT set_config('agentforge.tenant_id',%s,true)", (str(tenant_id),))


@contextmanager
def local_scope(config: Settings) -> Iterator[psycopg.Connection[dict[str, Any]]]:
    with connect(config) as conn:
        row = conn.execute("SELECT public.lab_tenant() AS tenant").fetchone()
        if row and row["tenant"]:
            bind(conn, row["tenant"])
        yield conn
