"""All counts are scoped to runs started inside one UTC interval."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from apps.api.contracts import Contract, Run, Timestamp
from apps.api.permissions import authorize
from packages.core.runtime import Settings
from packages.storage.scope import local_scope

View = Literal["all", "finished", "queue", "waiting", "tokens", "spend"]


class Summary(Contract):
    tenant_id: UUID
    start: Timestamp
    end: Timestamp
    updated: Timestamp
    total: int
    succeeded: int
    finished: int
    pending: int
    queue: int
    p95_ms: float | None
    tokens: int | None
    measured: int
    estimated: int
    token_limit: int | None
    org_limit: Decimal | None
    currency: str | None
    amount: Decimal | None


class Results(Contract):
    items: list[Run]
    next_cursor: UUID | None


def window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    if not start.tzinfo or not end.tzinfo or not timedelta(0) < end - start <= timedelta(days=31):
        raise HTTPException(422)
    return start.astimezone(UTC), end.astimezone(UTC)


def dashboard(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/overview")
    def summary(request: Request, start: Timestamp, end: Timestamp) -> Summary:
        since, until = window(start, end)
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "read")
            data = conn.execute(
                """
                WITH cohort AS (
                    SELECT r.*,r.state IN ('succeeded','failed','cancelled','expired') AS terminal
                    FROM runs r WHERE r.tenant_id=%s AND r.created_at>=%s AND r.created_at<%s
                ), durations AS (
                    SELECT c.id,extract(epoch FROM max(e.occurred_at)-c.created_at)*1000 AS ms
                    FROM cohort c JOIN events e ON e.tenant_id=c.tenant_id AND e.run_id=c.id
                    WHERE c.terminal AND e.kind=c.state GROUP BY c.id,c.created_at
                ), usage AS (
                    SELECT u.* FROM cohort c JOIN usage_entries u ON u.tenant_id=c.tenant_id AND u.run_id=c.id
                )
                SELECT now() AS updated,count(*) AS total,
                    count(*) FILTER(WHERE terminal) AS finished,
                    count(*) FILTER(WHERE state='succeeded') AS succeeded,
                    count(*) FILTER(WHERE state='waiting_approval') AS pending,
                    count(*) FILTER(WHERE state IN ('queued','retry_wait')) AS queue,
                    (SELECT percentile_cont(0.95) WITHIN GROUP(ORDER BY ms) FROM durations) AS p95_ms,
                    (SELECT count(*) FROM durations) AS measured,
                    (SELECT sum(quantity) FROM usage WHERE kind IN ('input','output')) AS tokens,
                    (SELECT count(*) FROM usage WHERE measurement='estimated') AS estimated,
                    (SELECT token_limit FROM budgets) AS token_limit,
                    (SELECT org_limit FROM budgets) AS org_limit,
                    (SELECT currency FROM budgets) AS currency,
                    (SELECT CASE WHEN count(amount)=count(*) AND count(DISTINCT currency)=1
                        AND min(currency)=(SELECT currency FROM budgets) THEN sum(amount) END FROM usage) AS amount
                FROM cohort
            """,
                (actor.tenant_id, since, until),
            ).fetchone()
            if data is None:
                raise HTTPException(503)
            return Summary(tenant_id=actor.tenant_id, start=since, end=until, **data)

    @router.get("/runs")
    def listing(
        request: Request,
        start: Timestamp,
        end: Timestamp,
        view: View = "all",
        cursor: UUID | None = None,
        limit: int = Query(default=20, ge=1, le=100),
    ) -> Results:
        since, until = window(start, end)
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "read")
            rows = conn.execute(
                """
                SELECT id,workflow_version_id,incident_id,strategy,state,version,created_at
                FROM runs r
                WHERE tenant_id=%s AND created_at>=%s AND created_at<%s AND
                CASE %s::text
                WHEN 'finished' THEN state IN ('succeeded','failed','cancelled','expired')
                WHEN 'queue' THEN state IN ('queued','retry_wait')
                WHEN 'waiting' THEN state='waiting_approval'
                WHEN 'tokens' THEN EXISTS(SELECT 1 FROM usage_entries u WHERE u.run_id=r.id AND u.kind IN ('input','output'))
                WHEN 'spend' THEN EXISTS(SELECT 1 FROM usage_entries u WHERE u.run_id=r.id AND u.amount IS NOT NULL)
                ELSE true END AND (%s::uuid IS NULL OR (created_at,id) < (
                    SELECT x.created_at,x.id FROM runs x WHERE x.id=%s AND x.tenant_id=r.tenant_id))
                ORDER BY created_at DESC,id DESC LIMIT %s
            """,
                (actor.tenant_id, since, until, view, cursor, cursor, limit + 1),
            ).fetchall()
            return Results(
                items=[Run(**r) for r in rows[:limit]],
                next_cursor=rows[limit - 1]["id"] if len(rows) > limit else None,
            )

    return router
