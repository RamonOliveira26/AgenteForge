"""Safe run details for members. Scope every query through the active organization."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from apps.api.contracts import Contract, Timestamp
from apps.api.permissions import authorize
from packages.core.policy import allowed
from packages.core.runtime import Settings
from packages.storage.scope import local_scope


class Plan(Contract):
    id: UUID
    name: str
    revision: int
    ticket: bool


class Leg(Contract):
    step: str
    model: str
    attempts: int
    units: int | None
    observed: Timestamp


class Details(Contract):
    parent_id: UUID | None
    agent_version: UUID
    sources: list[str]
    legs: list[Leg]
    audit: list[str]
    duration_ms: float | None
    first_ms: float | None
    wait_ms: float | None
    decision: str | None


def inspection(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/plans")
    def plans(request: Request) -> list[Plan]:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            rows = conn.execute("""
                SELECT w.id,w.name,w.revision,
                  (w.name IN ('triage-v1','lab') OR coalesce((w.graph->>'request_ticket')::boolean,false)) AS ticket
                FROM workflow_versions w JOIN baseline_versions b ON w.id=b.workflow_id AND w.tenant_id=b.tenant_id
                WHERE NOT EXISTS (SELECT 1 FROM disabled_versions d WHERE d.version_id=b.version_id)
                ORDER BY w.name,w.revision DESC LIMIT 100
            """)
            return [Plan(**row) for row in rows]

    @router.get("/runs/{run_id}/details")
    def details(request: Request, run_id: UUID) -> Details:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "read")
            row = conn.execute(
                """
                WITH spans AS (
                    SELECT kind,occurred_at,lead(occurred_at) OVER (ORDER BY sequence) AS following
                    FROM events WHERE run_id=%s
                )
                SELECT r.parent_id,p.version_id AS agent_version,a.status AS decision,
                    ARRAY(SELECT s.source_id FROM run_sources s WHERE s.run_id=r.id AND NOT EXISTS (
                        SELECT 1 FROM revoked_sources rev WHERE rev.incident_id=r.incident_id AND rev.source_id=s.source_id
                    ) ORDER BY s.source_id) AS sources,
                    extract(epoch FROM ((SELECT min(occurred_at) FROM spans WHERE kind='running')-r.created_at))*1000 AS first_ms,
                    extract(epoch FROM ((SELECT max(occurred_at) FROM spans WHERE kind IN
                        ('succeeded','failed','cancelled','expired'))-r.created_at))*1000 AS duration_ms,
                    (SELECT sum(extract(epoch FROM (coalesce(following,now())-occurred_at))*1000)
                     FROM spans WHERE kind='waiting_approval') AS wait_ms
                FROM runs r JOIN run_agents p ON p.tenant_id=r.tenant_id AND p.run_id=r.id
                LEFT JOIN approvals a ON a.tenant_id=r.tenant_id AND a.run_id=r.id
                WHERE r.id=%s
            """,
                (run_id, run_id),
            ).fetchone()
            if not row:
                raise HTTPException(404)
            legs = conn.execute(
                """
                SELECT step,model,count(DISTINCT attempt) AS attempts,sum(quantity) AS units,max(created_at) AS observed
                FROM usage_entries WHERE run_id=%s AND kind IN ('input','output')
                GROUP BY step,model ORDER BY observed,step
            """,
                (run_id,),
            ).fetchall()
            audit = []
            if allowed(actor.roles, "audit", active=True):
                audit = [
                    a["action"]
                    for a in conn.execute(
                        """
                    SELECT action FROM audit_log WHERE target=%s ORDER BY sequence LIMIT 100
                """,
                        (run_id,),
                    )
                ]
            return Details(**row, legs=[Leg(**leg) for leg in legs], audit=audit)

    return router
