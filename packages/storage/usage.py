"""Decimal rates per million tokens. Call inside an existing tenant transaction."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Any
from uuid import UUID

import psycopg

from packages.models.base import Usage

Connection = psycopg.Connection[dict[str, Any]]


@dataclass(frozen=True)
class Price:
    id: UUID
    input_rate: Decimal
    output_rate: Decimal
    currency: str

    def quote(self, incoming: int, outgoing: int) -> Decimal:
        if min(incoming, outgoing) < 0 or min(self.input_rate, self.output_rate) < 0:
            raise ValueError("Negative cost or units")
        with localcontext() as ctx:
            ctx.prec = 48
            return (incoming * self.input_rate + outgoing * self.output_rate) / 1_000_000


def lookup(conn: Connection, provider: str, model: str, at: datetime) -> Price | None:
    if at.tzinfo is None:
        raise ValueError("Absolute pricing time required")
    row = conn.execute(
        """
        SELECT id,input_rate,output_rate,currency FROM price_book
        WHERE provider=%s AND model=%s AND valid_from<=%s ORDER BY valid_from DESC LIMIT 1
    """,
        (provider, model, at),
    ).fetchone()
    return Price(**row) if row else None


def record(
    conn: Connection,
    tenant: UUID,
    run: UUID,
    step: str,
    provider: str,
    model: str,
    attempt: UUID,
    usage: Usage | None,
    price: Price | None,
    infrastructure: tuple[Decimal, str] | None = None,
) -> None:
    def append(
        kind: str,
        n: int | None,
        mode: str,
        cost: Decimal | None,
        currency: str | None,
        revision: UUID | None,
    ) -> None:
        values = (
            tenant,
            run,
            step,
            provider,
            model,
            attempt,
            kind,
            n,
            mode,
            cost,
            currency,
            revision,
        )
        inserted = conn.execute(
            """
            INSERT INTO usage_entries(tenant_id,run_id,step,provider,model,attempt,kind,
                quantity,measurement,amount,currency,price_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
        """,
            values,
        )
        if not inserted.rowcount:
            current = conn.execute(
                """
                SELECT tenant_id,run_id,step,provider,model,attempt,kind,quantity,
                    measurement,amount,currency,price_id FROM usage_entries
                WHERE tenant_id=%s AND attempt=%s AND kind=%s
            """,
                (tenant, attempt, kind),
            ).fetchone()
            if not current or tuple(current.values()) != values:
                raise ValueError("Conflicting duplicate usage")

    mode = "unavailable" if usage is None else "estimated" if usage.estimated else "measured"
    for kind, qty in (
        ("input", usage.input_tokens if usage else None),
        ("output", usage.output_tokens if usage else None),
    ):
        amount = None
        if price and qty is not None:
            amount = price.quote(qty, 0) if kind == "input" else price.quote(0, qty)
        append(
            kind,
            qty,
            mode,
            amount,
            price.currency if price and amount is not None else None,
            price.id if price else None,
        )
    if infrastructure is not None:
        append("infra", None, "local", infrastructure[0], infrastructure[1], None)
