"""Redacted, tenant-bound comparison of two distinct completed runs."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response

from apps.api.contracts import Contract
from apps.api.permissions import authorize
from packages.core.investigation import Report, Source
from packages.core.reports import ground
from packages.core.runtime import Settings
from packages.storage.scope import local_scope
from packages.storage.usage import Connection


class Side(Contract):
    id: UUID
    incident_id: str
    strategy: Literal["single", "multi"]
    workflow_version_id: UUID
    agent_version: UUID
    first_ms: float | None
    duration_ms: float | None
    amount: Decimal | None
    currency: str | None
    model: str | None
    citations: list[str]
    finding: str


class Comparison(Contract):
    left: Side
    right: Side
    compatible: bool
    cost_difference: Decimal | None


def compare(left: Side, right: Side) -> Comparison:
    if left.incident_id != right.incident_id or left.id == right.id:
        raise HTTPException(422)
    compatible = bool(
        left.currency
        and left.currency == right.currency
        and left.model
        and left.model == right.model
    )
    delta = (
        right.amount - left.amount
        if compatible and left.amount is not None and right.amount is not None
        else None
    )
    return Comparison(left=left, right=right, compatible=compatible, cost_difference=delta)


def read(conn: Connection, identifier: UUID) -> Side:
    row = conn.execute(
        """
        WITH spans AS (
            SELECT kind,occurred_at,lead(occurred_at) OVER(ORDER BY sequence) AS following
            FROM events WHERE run_id=%s
        ), timing AS (
            SELECT max(occurred_at) FILTER (WHERE kind='succeeded') AS finished,
                coalesce(sum(following-occurred_at) FILTER (WHERE kind='waiting_approval'),interval '0') AS waited
            FROM spans
        ), prices AS (
            SELECT min(created_at) FILTER (WHERE kind='output') AS first_output,CASE WHEN count(DISTINCT currency)=1 AND count(amount)=count(*) THEN sum(amount) END AS amount,
                CASE WHEN count(DISTINCT currency)=1 THEN min(currency) END AS currency,
                CASE WHEN count(DISTINCT model)=1 THEN min(model) END AS model
            FROM usage_entries WHERE run_id=%s
        )
        SELECT r.id,r.incident_id,r.strategy,r.workflow_version_id,p.version_id AS agent_version,
          extract(epoch FROM (a.first_output-r.created_at))*1000 AS first_ms,
          extract(epoch FROM (t.finished-r.created_at-t.waited))*1000 AS duration_ms,
          a.amount,a.currency,a.model,e.payload,i.sources,
          ARRAY(SELECT source_id FROM revoked_sources v WHERE v.incident_id=r.incident_id) AS revoked
        FROM runs r JOIN incidents i USING(tenant_id,incident_id)
        JOIN run_agents p ON p.tenant_id=r.tenant_id AND p.run_id=r.id
        JOIN events e ON e.tenant_id=r.tenant_id AND e.run_id=r.id AND e.kind='report'
        CROSS JOIN timing t CROSS JOIN prices a WHERE r.id=%s AND r.state='succeeded'
    """,
        (identifier, identifier, identifier),
    ).fetchone()
    if not row:
        raise HTTPException(404)
    revoked = set(row.pop("revoked"))
    try:
        sources = [Source.model_validate(s) for s in row.pop("sources") if s["id"] not in revoked]
        report = ground(Report.model_validate(row.pop("payload")), sources)
        return Side(**row, citations=report.citations, finding=report.finding)
    except ValueError as exc:
        raise HTTPException(409) from exc


def comparisons(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/compare")
    def results(request: Request, left: UUID, right: UUID) -> Comparison:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "read")
            report = compare(read(conn, left), read(conn, right))
            if actor != authorize(conn, config, request, "read"):
                raise HTTPException(403)
            return report

    @router.get("/compare/export")
    def export(
        request: Request, left: UUID, right: UUID, locale: Literal["pt-BR", "en"] = "pt-BR"
    ) -> Response:
        data = results(request, left, right)
        pt = locale == "pt-BR"
        lines = ["# Comparação de execuções" if pt else "# Run comparison"]
        for row in (data.left, data.right):
            lines.extend(
                [
                    "",
                    f"## {row.incident_id} · {row.strategy}",
                    str(row.id),
                    (("Modelo" if pt else "Model") + " · " + (row.model or "—")),
                    (("Resultado" if pt else "Result") + " · " + row.finding),
                    (("Fontes" if pt else "Sources") + " · " + (", ".join(row.citations) or "—")),
                    (("Fluxo" if pt else "Workflow") + " · " + str(row.workflow_version_id)),
                    (("Agente" if pt else "Agent") + " · " + str(row.agent_version)),
                    (
                        ("Primeira saída" if pt else "First output")
                        + " · "
                        + str(row.first_ms if row.first_ms is not None else "—")
                        + " ms"
                    ),
                    (
                        ("Duração ativa" if pt else "Active duration")
                        + " · "
                        + str(row.duration_ms if row.duration_ms is not None else "—")
                        + " ms"
                    ),
                    (
                        ("Custo" if pt else "Cost")
                        + " · "
                        + (
                            str(row.amount) + " " + str(row.currency)
                            if row.amount is not None
                            else "—"
                        )
                    ),
                ]
            )
        lines.append(
            ("Diferença de custo" if pt else "Cost difference")
            + " · "
            + (
                f"{data.cost_difference} {data.left.currency}"
                if data.cost_difference is not None
                else "—"
            )
        )
        # Re-read access and grounding after formatting, before disclosing bytes.
        if results(request, left, right) != data:
            raise HTTPException(409)
        return Response(
            "\n\n".join(lines),
            media_type="text/markdown",
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": 'attachment; filename="comparison.md"',
            },
        )

    return router
