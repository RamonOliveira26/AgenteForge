"""Pre-dispatch reservations under a tenant transaction lock. All times are UTC."""

from decimal import Decimal
from uuid import UUID

from packages.models.base import GenerationError, Usage
from packages.storage.usage import Connection, Price


def reserve(
    conn: Connection,
    org: UUID,
    run: UUID,
    agent: UUID,
    attempt: UUID,
    incoming: int,
    outgoing: int,
    *,
    paid: bool,
    price_id: UUID | None = None,
) -> None:
    if incoming < 0 or outgoing < 1 or paid != (price_id is not None):
        raise GenerationError("policy")
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,42))", (str(org),))
    budget = conn.execute("SELECT * FROM budgets WHERE tenant_id=%s", (org,)).fetchone()
    if not budget:
        raise GenerationError("policy")
    amount = Decimal(0)
    if paid:
        row = conn.execute(
            """
            SELECT id,input_rate,output_rate,currency FROM price_book
            WHERE tenant_id=%s AND id=%s AND currency=%s AND valid_from<=now()
        """,
            (org, price_id, budget["currency"]),
        ).fetchone()
        if not row:
            raise GenerationError("policy")
        amount = Price(**row).quote(incoming, outgoing)
    sums = conn.execute(
        """
        SELECT coalesce(sum(cost),0) AS total,
          coalesce(sum(cost) FILTER(WHERE run_id=%s),0) AS run,
          coalesce(sum(cost) FILTER(WHERE agent_id=%s),0) AS agent,
          coalesce(sum(units),0) AS tokens
        FROM (
          SELECT run_id,agent_id,coalesce(actual,ceiling) AS cost,
                 coalesce(actual_tokens,tokens) AS units
          FROM reservations WHERE tenant_id=%s AND state<>'cancelled'
          AND (starts_at=date_trunc('day',now(),'UTC') OR run_id=%s OR state IN ('sent','pending','held'))
        ) AS current_usage
    """,
        (run, agent, org, run),
    ).fetchone()
    if (
        not sums
        or sums["total"] + amount > budget["org_limit"]
        or sums["run"] + amount > budget["run_limit"]
        or sums["agent"] + amount > budget["agent_limit"]
        or sums["tokens"] + incoming + outgoing > budget["token_limit"]
    ):
        raise GenerationError("policy")
    if not conn.execute(
        """
        INSERT INTO reservations(tenant_id,attempt,run_id,agent_id,price_id,expires_at,ceiling,tokens,paid)
        VALUES (%s,%s,%s,%s,%s,now()+interval '5 minutes',%s,%s,%s)
        ON CONFLICT DO NOTHING
    """,
        (org, attempt, run, agent, price_id, amount, incoming + outgoing, paid),
    ).rowcount:
        raise GenerationError("policy")


def dispatch(conn: Connection, attempt: UUID) -> None:
    if not conn.execute(
        """
        UPDATE reservations SET state='sent'
        WHERE attempt=%s AND state='held' AND expires_at>clock_timestamp()
    """,
        (attempt,),
    ).rowcount:
        raise GenerationError("policy")


def cancel(conn: Connection, attempt: UUID) -> None:
    conn.execute(
        """
        UPDATE reservations SET state=CASE WHEN state='held' THEN 'cancelled' ELSE 'pending' END
        WHERE attempt=%s AND state IN ('held','sent')
    """,
        (attempt,),
    )


def settle(conn: Connection, attempt: UUID, usage: Usage | None) -> None:
    row = conn.execute(
        """
        SELECT r.state,r.paid,r.price_id,p.input_rate,p.output_rate,p.currency
        FROM reservations r LEFT JOIN price_book p ON r.price_id=p.id
        WHERE attempt=%s FOR UPDATE OF r
    """,
        (attempt,),
    ).fetchone()
    if not row or row["state"] not in ("sent", "pending", "settled"):
        raise GenerationError("policy")
    if row["state"] == "settled":
        return
    if not usage or (row["paid"] and usage.estimated):
        cancel(conn, attempt)
        return
    amount = Decimal(0)
    if row["paid"]:
        price = Price(row["price_id"], row["input_rate"], row["output_rate"], row["currency"])
        amount = price.quote(usage.input_tokens, usage.output_tokens)
    conn.execute(
        """
        UPDATE reservations SET state='settled',actual=%s,actual_tokens=%s WHERE attempt=%s
    """,
        (amount, usage.input_tokens + usage.output_tokens, attempt),
    )


def reconcile(conn: Connection) -> int:
    return conn.execute("""
        UPDATE reservations SET state=CASE WHEN state='sent' THEN 'pending' ELSE 'cancelled' END
        WHERE expires_at<=now() AND state IN ('held','sent')
    """).rowcount
