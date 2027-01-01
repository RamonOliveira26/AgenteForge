from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from apps.api.contracts import Contract
from apps.api.members import Role
from apps.api.permissions import authorize
from packages.core.runtime import Settings, ready
from packages.storage.scope import local_scope
from packages.storage.usage import Connection


class Roster(Contract):
    user_id: UUID
    status: str
    roles: list[Role]


class Limit(Contract):
    token_limit: int = Field(ge=1, le=1000000000)
    expected: int = Field(ge=1)


class Profile(Contract):
    provider: str
    model: str
    token_limit: int
    estimated_tokens: int
    measured_tokens: int
    amount: Decimal | None
    currency: str | None
    healthy: bool
    configured: dict[str, bool]
    scopes: list[str]


def budget_check(conn: Connection, tenant: UUID) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,42))", (str(tenant),))
    row = conn.execute(
        """
        SELECT b.token_limit,coalesce((SELECT sum(quantity) FROM usage_entries u WHERE u.tenant_id=b.tenant_id
            AND u.kind IN ('input','output') AND u.created_at>=date_trunc('day',now(),'UTC')),0) AS used
        FROM budgets b WHERE b.tenant_id=%s
    """,
        (tenant,),
    ).fetchone()
    if not row or row["used"] + 512 > row["token_limit"]:
        raise HTTPException(429)


def governance(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/admin")

    @router.get("/roster")
    def roster(request: Request) -> list[Roster]:
        with local_scope(config) as conn:
            authorize(conn, config, request, "manage")
            return [
                Roster(**row)
                for row in conn.execute("""
                SELECT user_id,status,roles FROM memberships ORDER BY user_id LIMIT 100
            """)
            ]

    @router.get("/profile")
    def profile(request: Request) -> Profile:
        with local_scope(config) as conn:
            authorize(conn, config, request, "audit")
            row = conn.execute("""
                SELECT b.token_limit,b.currency,
                    coalesce(sum(u.quantity) FILTER(WHERE u.measurement='estimated'),0) AS estimated_tokens,
                    coalesce(sum(u.quantity) FILTER(WHERE u.measurement='measured'),0) AS measured_tokens,
                    CASE WHEN count(u.amount)=count(*) AND count(DISTINCT u.currency)=1
                        AND min(u.currency)=b.currency THEN sum(u.amount) END AS amount
                FROM budgets b LEFT JOIN usage_entries u ON u.tenant_id=b.tenant_id
                    AND u.created_at>=date_trunc('day',now(),'UTC')
                GROUP BY b.token_limit,b.currency
            """).fetchone()
            if not row:
                raise HTTPException(404)
            grants = conn.execute("""
                SELECT DISTINCT definition->>'scope' AS scope FROM capabilities c
                LEFT JOIN revoked_tools d USING(tenant_id,name,version)
                WHERE d.name IS NULL ORDER BY scope
            """)
            return Profile(
                **row,
                provider=config.inference,
                model="simulation/rules-v1" if config.inference == "simulation" else "local",
                scopes=[r["scope"] for r in grants],
                healthy=ready(config),
                configured={
                    "database": bool(config.database_url),
                    "queue": bool(config.redis_url),
                    "oidc": config.identity,
                },
            )

    @router.put("/limit")
    def budget(request: Request, body: Limit) -> Limit:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "budget")
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,42))", (str(actor.tenant_id),)
            )
            conn.execute("SELECT set_config('agentforge.actor',%s,true)", (str(actor.user_id),))
            if not conn.execute(
                """
                UPDATE budgets SET token_limit=%s WHERE tenant_id=%s AND token_limit=%s
            """,
                (body.token_limit, actor.tenant_id, body.expected),
            ).rowcount:
                raise HTTPException(409)
            return body

    return router
