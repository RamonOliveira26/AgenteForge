from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from apps.api.contracts import Contract
from apps.api.permissions import authorize
from packages.core.runtime import Settings
from packages.storage.scope import local_scope


class Subtotal(Contract):
    step: str
    kind: Literal["input", "output", "infra"]
    measurement: Literal["estimated", "measured", "unavailable", "local"]
    units: int | None
    currency: str | None
    amount: Decimal | None
    attempts: int


class UsageReport(Contract):
    run_id: UUID
    items: list[Subtotal]


def usage_routes(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/runs/{run_id}/usage")
    def usage(request: Request, run_id: UUID) -> UsageReport:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            if not conn.execute("SELECT id FROM runs WHERE id=%s", (run_id,)).fetchone():
                raise HTTPException(404)
            rows = conn.execute(
                """
                SELECT step,kind,measurement,currency,sum(quantity) AS units,sum(amount) AS amount,
                       count(*) AS attempts
                FROM usage_entries WHERE run_id=%s GROUP BY step,kind,measurement,currency
                ORDER BY step,kind,measurement,currency
            """,
                (run_id,),
            ).fetchall()
            return UsageReport(run_id=run_id, items=[Subtotal(**r) for r in rows])

    return router
