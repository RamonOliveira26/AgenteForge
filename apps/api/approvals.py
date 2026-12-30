from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import Field

from apps.api.contracts import Contract, Timestamp
from apps.api.mutations import claim
from apps.api.permissions import authorize
from packages.core.approvals import fingerprint
from packages.core.policy import allowed
from packages.core.runtime import Settings
from packages.storage.scope import local_scope
from packages.storage.usage import Connection
from packages.tools.catalog import Ticket


class Review(Contract):
    id: UUID
    run_id: UUID
    requester: UUID
    workflow_version_id: UUID
    digest: str
    version: int
    risk: str
    args: Ticket
    status: str
    justification: str
    expires_at: Timestamp
    server_time: Timestamp
    citations: list[str]
    unchanged: bool


class Decision(Contract):
    verdict: Literal["approved", "denied"]
    reason: str = Field(min_length=3, max_length=300, pattern=r"^\S[^\r\n]*$")
    expected_version: int = Field(ge=1)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Bound(Decision):
    request_id: UUID


class Outcome(Contract):
    status: str
    code: int


def wake(conn: Connection, tenant: UUID, run: UUID, version: int) -> None:
    if not conn.execute(
        """
        UPDATE runs SET state='queued',version=version+1
        WHERE tenant_id=%s AND id=%s AND version=%s AND state='waiting_approval'
    """,
        (tenant, run, version),
    ).rowcount:
        raise HTTPException(409)
    conn.execute(
        """
        UPDATE run_controls SET deadline=clock_timestamp()+interval '5 minutes'
        WHERE tenant_id=%s AND run_id=%s
    """,
        (tenant, run),
    )
    conn.execute(
        """
        INSERT INTO events(tenant_id,run_id,sequence,kind)
        SELECT %s,%s,coalesce(max(sequence),0)+1,'queued' FROM events
        WHERE tenant_id=%s AND run_id=%s
    """,
        (tenant, run, tenant, run),
    )


def approvals(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/approvals")

    @router.get("")
    def pending(request: Request) -> list[Review]:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "read")
            rows = conn.execute("""
                SELECT a.id,a.run_id,a.requester,a.workflow_version_id,a.digest,a.version,
                    a.risk,a.args,a.status,a.justification,a.expires_at,clock_timestamp() AS server_time,
                    ARRAY(SELECT source_id FROM jsonb_array_elements_text(a.report->'citations') AS refs(source_id)
                          WHERE NOT EXISTS(SELECT 1 FROM revoked_sources v WHERE v.tenant_id=r.tenant_id
                           AND v.incident_id=r.incident_id AND v.source_id=refs.source_id)) AS citations
                FROM approvals a
                JOIN runs r ON r.tenant_id=a.tenant_id AND r.id=a.run_id
                WHERE a.status='waiting' AND r.state='waiting_approval'
                ORDER BY a.expires_at LIMIT 100
            """).fetchall()
            return [
                Review(**row,unchanged=row["digest"]==fingerprint(
                    row["args"],row["workflow_version_id"],row["run_id"]))
                for row in rows
                if row["requester"] == actor.user_id
                or allowed(
                    actor.roles,
                    "approve",
                    active=True,
                    actor=actor.user_id,
                    requester=row["requester"],
                )
            ]

    @router.post("/{request_id}/decisions")
    def decide(
        request: Request,
        request_id: UUID,
        body: Decision,
        idempotency_key: Annotated[str, Header(min_length=1, max_length=128)],
    ) -> Outcome:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "read")
            token = claim(
                conn,
                actor,
                "decide",
                idempotency_key,
                Bound(request_id=request_id, **body.model_dump()),
            )
            if token.cached:
                outcome = Outcome.model_validate(token.cached)
            else:
                row = conn.execute(
                    """
                    SELECT a.*,r.version AS run_version,r.state AS phase,r.workflow_version_id AS current_workflow
                    FROM approvals a JOIN runs r ON r.id=a.run_id AND r.tenant_id=a.tenant_id
                    WHERE a.id=%s FOR UPDATE OF a,r
                """,
                    (request_id,),
                ).fetchone()
                if not row:
                    raise HTTPException(404)
                member = conn.execute(
                    """
                    SELECT m.roles FROM memberships m JOIN users u ON u.id=m.user_id
                    WHERE m.tenant_id=%s AND m.user_id=%s AND m.status='active' AND u.status='active'
                    FOR SHARE OF m
                """,
                    (actor.tenant_id, actor.user_id),
                ).fetchone()
                if not member or not allowed(
                    member["roles"],
                    "approve",
                    active=True,
                    actor=actor.user_id,
                    requester=row["requester"],
                ):
                    outcome = Outcome(status="unauthorized", code=403)
                elif (
                    row["status"] != "waiting"
                    or row["phase"] != "waiting_approval"
                    or row["version"] != body.expected_version
                ):
                    outcome = Outcome(status="stale", code=409)
                elif row["expires_at"] <= datetime.now(UTC):
                    outcome = Outcome(status="expired", code=410)
                elif row["workflow_version_id"] != row["current_workflow"] or row[
                    "digest"
                ] != fingerprint(row["args"], row["current_workflow"], row["run_id"]):
                    outcome = Outcome(status="invalid", code=409)
                elif row["digest"] != body.digest:
                    outcome = Outcome(status="stale", code=409)
                else:
                    outcome = Outcome(status=body.verdict, code=200)
                if outcome.status not in {"stale", "unauthorized"}:
                    conn.execute(
                        """
                        UPDATE approvals SET status=%s,decided_by=%s,reason=%s,version=version+1
                        WHERE id=%s AND status='waiting'
                    """,
                        (outcome.status, actor.user_id, body.reason, request_id),
                    )
                    wake(conn, actor.tenant_id, row["run_id"], row["run_version"])
                conn.execute(
                    """
                    INSERT INTO decision_log(tenant_id,request_id,actor,verdict) VALUES(%s,%s,%s,%s)
                """,
                    (actor.tenant_id, request_id, actor.user_id, outcome.status),
                )
                token.finish(conn, outcome.model_dump())
        if outcome.code != 200:
            raise HTTPException(outcome.code)
        return outcome

    return router
