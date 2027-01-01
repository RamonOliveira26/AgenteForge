from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response

from apps.api.contracts import CaseID, Contract, Event, Events, Incident, Page, Run
from apps.api.governance import budget_check
from apps.api.mutations import claim
from apps.api.permissions import authorize
from packages.core.instruments import admitted
from packages.core.investigation import Report, Source
from packages.core.reports import Grounded, ground, markdown
from packages.core.runtime import Settings
from packages.core.tracing import parent as trace_parent
from packages.core.tracing import span
from packages.storage.capacity import Capacity, admit, measure
from packages.storage.scope import local_scope


class DiagnosisRequest(Contract):
    workflow_version_id: UUID
    incident_id: CaseID
    strategy: Literal["single", "multi"]


class Start(DiagnosisRequest):
    request_ticket: bool=False


class Replay(Contract):
    parent_id: UUID


class Lab(Contract):
    workflow_version_id: UUID
    incidents: list[Incident]


def lab_routes(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/queue")
    def capacity(request: Request) -> Capacity:
        with local_scope(config) as conn:
            actor=authorize(conn,config,request,"read")
            return measure(conn,actor.tenant_id)

    @router.get("/lab")
    def discovery(request: Request) -> Lab:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            row = conn.execute("""
                SELECT w.id, w.tenant_id FROM workflow_versions w
                JOIN organizations o ON o.id=w.tenant_id
                WHERE w.name=%s AND w.revision=1
            """,("investigation" if config.external else "lab",)).fetchone()
            if row is None:
                raise HTTPException(404)
            cases = conn.execute("""
                SELECT incident_id, title, observed_at FROM incidents
                WHERE tenant_id=%s ORDER BY incident_id LIMIT 100
            """, (row["tenant_id"],)).fetchall()
            return Lab(workflow_version_id=row["id"], incidents=[Incident(**c) for c in cases])

    @router.get("/incidents/{case_id}")
    def incident(request: Request, case_id: CaseID) -> Incident:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            row = conn.execute("""
                SELECT incident_id,title,observed_at FROM incidents i
                JOIN organizations o ON o.id=i.tenant_id
                WHERE i.incident_id=%s
            """, (case_id,)).fetchone()
            if not row:
                raise HTTPException(404)
            return Incident(**row)

    @router.post("/runs", status_code=202)
    @span("api.admit")
    def start(request: Request, body: Start, response: Response,
              idempotency_key: Annotated[str, Header(min_length=1, max_length=128)]) -> Run:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "execute")
            if config.external and (body.request_ticket or body.strategy!="single"):
                raise HTTPException(409)
            # Preserve canonical hashes of investigations admitted before approvals.
            intent = body if body.request_ticket else DiagnosisRequest(**body.model_dump(exclude={"request_ticket"}))
            reservation = claim(conn, actor, "run", idempotency_key, intent)
            if reservation.cached:
                saved = Run.model_validate(reservation.cached)
                response.headers["Location"] = f"/api/v1/runs/{saved.id}"
                return saved
            idempotency_key = str(reservation.id)
            digest = reservation.digest
            target = conn.execute("""
                SELECT o.id,w.graph,w.name FROM organizations o
                JOIN workflow_versions w ON w.tenant_id=o.id
                JOIN incidents i ON i.tenant_id=o.id
                WHERE w.id=%s AND i.incident_id=%s
            """, (body.workflow_version_id, body.incident_id)).fetchone()
            if not target:
                raise HTTPException(404)
            if body.request_ticket and target["name"] not in {"lab","triage-v1"} and not (
                target["graph"] and target["graph"].get("request_ticket")
            ):
                raise HTTPException(403)
            org = target["id"]
            budget_check(conn,org)
            admit(conn,org)
            created = conn.execute("""
                INSERT INTO runs (tenant_id, workflow_version_id, incident_id, strategy, key, body_hash, requested_by,request_ticket)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,key) DO NOTHING RETURNING id
            """, (org, body.workflow_version_id, body.incident_id, body.strategy,
                  idempotency_key, digest, actor.user_id,body.request_ticket)).fetchone()
            if created:
                if context:=trace_parent():
                    conn.execute("INSERT INTO run_traces VALUES(%s,%s,%s)",(org,created["id"],context))
                pin=conn.execute("""
                    INSERT INTO run_agents(tenant_id,run_id,version_id)
                    SELECT b.tenant_id,%s,b.version_id FROM baseline_versions b
                    WHERE b.tenant_id=%s AND b.workflow_id=%s
                    AND NOT EXISTS (SELECT 1 FROM disabled_versions d WHERE d.version_id=b.version_id)
                """,(created["id"],org,body.workflow_version_id))
                if not pin.rowcount or (body.strategy=="multi" and config.inference=="ollama"):
                    raise HTTPException(409)
                conn.execute("""
                    INSERT INTO events (tenant_id, run_id, sequence, kind) VALUES (%s,%s,1,'queued')
                """, (org, created["id"]))
            row = conn.execute("""
                SELECT id,workflow_version_id,incident_id,strategy,state,version,created_at,body_hash
                FROM runs WHERE tenant_id=%s AND key=%s
            """, (org, idempotency_key)).fetchone()
            if not row or row.pop("body_hash") != digest:
                raise HTTPException(409)
            result = Run(**row)
            reservation.finish(conn, result.model_dump(mode='json'))
            if created:
                admitted.inc()
            response.headers["Location"] = f"/api/v1/runs/{result.id}"
            return result

    @router.post("/runs/{run_id}/cancel", status_code=202)
    def cancel(request: Request, run_id: UUID, response: Response,
               idempotency_key: Annotated[str, Header(min_length=1, max_length=128)]) -> Run:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "execute")
            reservation = claim(conn,actor,"cancel",idempotency_key,Replay(parent_id=run_id))
            if reservation.cached:
                result=Run.model_validate(reservation.cached)
            else:
                key=(actor.tenant_id,run_id)
                prior=conn.execute("""
                    SELECT version,state FROM runs WHERE tenant_id=%s AND id=%s FOR NO KEY UPDATE
                """,key).fetchone()
                if not prior:
                    raise HTTPException(404)
                if prior["state"] not in ("queued","running","retry_wait","waiting_approval"):
                    raise HTTPException(409)
                updated=conn.execute("""
                    UPDATE runs SET version=version+1,state='cancelled'
                    WHERE tenant_id=%s AND id=%s AND version=%s
                    RETURNING id,workflow_version_id,incident_id,strategy,state,version,created_at
                """,(*key,prior["version"])).fetchone()
                if not updated:
                    raise HTTPException(409)
                conn.execute("UPDATE run_controls SET cancelled=true,wake_at=NULL WHERE tenant_id=%s AND run_id=%s",key)
                conn.execute("""
                    UPDATE outbox SET complete_at=now() WHERE tenant_id=%s AND run_id=%s AND complete_at IS NULL
                """,key)
                conn.execute("""
                    INSERT INTO events(tenant_id,run_id,sequence,kind)
                    SELECT %s,%s,coalesce(max(sequence),0)+1,'cancelled' FROM events
                    WHERE tenant_id=%s AND run_id=%s
                """,(*key,*key))
                result=Run(**updated)
                reservation.finish(conn,result.model_dump(mode="json"))
            response.headers["Location"]=f"/api/v1/runs/{result.id}"
            return result

    @router.post("/runs/{run_id}/replay", status_code=202)
    @span("api.replay")
    def replay(request: Request, run_id: UUID, response: Response,
               idempotency_key: Annotated[str, Header(min_length=1, max_length=128)]) -> Run:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "execute")
            reservation = claim(conn, actor, "replay", idempotency_key, Replay(parent_id=run_id))
            if reservation.cached:
                result = Run.model_validate(reservation.cached)
            else:
                parent = conn.execute("""
                    SELECT state, strategy, request_ticket FROM runs WHERE tenant_id=%s AND id=%s FOR SHARE
                """, (actor.tenant_id, run_id)).fetchone()
                if not parent:
                    raise HTTPException(404)
                if config.external and (parent["strategy"] != "single" or parent["request_ticket"]):
                    raise HTTPException(409)
                if parent["state"] not in {"failed", "succeeded", "cancelled", "expired"}:
                    raise HTTPException(409)
                budget_check(conn,actor.tenant_id)
                admit(conn,actor.tenant_id)
                row = conn.execute("""
                    INSERT INTO runs (tenant_id,workflow_version_id,incident_id,strategy,
                                      key,body_hash,requested_by,parent_id)
                    SELECT tenant_id,workflow_version_id,incident_id,strategy,%s,%s,%s,id
                    FROM runs WHERE tenant_id=%s AND id=%s
                    RETURNING id,workflow_version_id,incident_id,strategy,state,version,created_at
                """, (str(reservation.id), reservation.digest, actor.user_id, actor.tenant_id,
                      run_id)).fetchone()
                if not row:
                    raise HTTPException(409)
                result = Run(**row)
                if context:=trace_parent():
                    conn.execute("INSERT INTO run_traces VALUES(%s,%s,%s)",(actor.tenant_id,result.id,context))
                pins = conn.execute("""
                    INSERT INTO run_agents (tenant_id,run_id,version_id)
                    SELECT tenant_id,%s,version_id FROM run_agents
                    WHERE tenant_id=%s AND run_id=%s AND NOT EXISTS (
                        SELECT 1 FROM run_agents a JOIN disabled_versions d USING (version_id)
                        WHERE a.run_id=%s AND a.tenant_id=%s)
                """, (result.id, actor.tenant_id, run_id, run_id, actor.tenant_id))
                if not pins.rowcount:
                    raise HTTPException(409)
                conn.execute("""
                    INSERT INTO events (tenant_id,run_id,sequence,kind) VALUES (%s,%s,1,'queued')
                """, (actor.tenant_id, result.id))
                reservation.finish(conn, result.model_dump(mode="json"))
                admitted.inc()
            response.headers["Location"] = f"/api/v1/runs/{result.id}"
            return result

    @router.get("/runs/{run_id}")
    def snapshot(request: Request, run_id: UUID) -> Run:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            row = conn.execute("""
                SELECT r.id,workflow_version_id,incident_id,strategy,state,version,created_at
                FROM runs r JOIN organizations o ON o.id=r.tenant_id
                WHERE r.id=%s
            """, (run_id,)).fetchone()
            if not row:
                raise HTTPException(404)
            return Run(**row)

    @router.get("/runs/{run_id}/events")
    def history(request: Request, run_id: UUID, page: Annotated[Page, Query()]) -> Events:
        snapshot(request, run_id)
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            rows = conn.execute("""
                SELECT run_id,sequence,kind,occurred_at FROM events e
                JOIN organizations o ON o.id=e.tenant_id
                WHERE run_id=%s AND sequence>%s ORDER BY sequence LIMIT %s
            """, (run_id, page.after(), page.limit + 1)).fetchall()
            return Events.window([Event(**row) for row in rows], page)

    @router.get("/runs/{run_id}/report")
    def report(request: Request, run_id: UUID) -> Grounded:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            row = conn.execute("""
                SELECT payload FROM events e JOIN organizations o ON o.id=e.tenant_id
                WHERE run_id=%s AND kind='report'
            """, (run_id,)).fetchone()
            if not row:
                raise HTTPException(404)
            if "confidence" not in row["payload"]:
                row["payload"].update(
                    confidence="unknown" if row["payload"]["finding"]=="insufficient_evidence" else "tentative",
                    limitations="Legacy simulation without an uncertainty estimate.",
                    next_action="Repeat the investigation with the current version.")
            incident=conn.execute("""
                SELECT i.sources,t.status AS action,
                    ARRAY(SELECT source_id FROM revoked_sources x
                        WHERE x.tenant_id=r.tenant_id AND x.incident_id=r.incident_id) AS revoked
                FROM runs r JOIN incidents i ON r.tenant_id=i.tenant_id AND r.incident_id=i.incident_id
                LEFT JOIN approvals a ON r.tenant_id=a.tenant_id AND a.run_id=r.id
                LEFT JOIN ticket_receipts t ON a.tenant_id=t.tenant_id AND t.approval_id=a.id
                WHERE r.id=%s
            """,(run_id,)).fetchone()
            if not incident:
                raise HTTPException(404)
            sources=[Source.model_validate(s) for s in incident["sources"] if s["id"] not in incident["revoked"]]
            try:
                return ground(Report.model_validate(row["payload"]),sources,incident["action"] or "none")
            except ValueError as exc:
                raise HTTPException(409) from exc

    @router.get("/runs/{run_id}/report/export")
    def download(request: Request,run_id: UUID,format: Literal["json","md"]="json") -> Response:
        result=report(request,run_id)
        content=markdown(result) if format=="md" else result.model_dump_json()
        return Response(content,media_type="text/markdown" if format=="md" else "application/json",
            headers={"Content-Disposition":f'attachment; filename="report-{run_id}.{format}"'})

    return router
