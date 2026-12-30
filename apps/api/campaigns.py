"""Tenant-scoped, immutable benchmark summaries. Only the offline evaluator sees case labels."""

import csv
from io import StringIO
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response

from apps.api.contracts import Contract
from apps.api.permissions import authorize
from packages.core.campaigns import Campaign, Hash, regression
from packages.core.runtime import Settings
from packages.storage.scope import local_scope
from packages.storage.usage import Connection


class CampaignReview(Contract):
    campaign: Campaign
    eligible: bool
    published: bool


def fetch(conn: Connection, identifier: str) -> Campaign:
    item = conn.execute("SELECT report FROM campaigns WHERE evidence=%s", (identifier,)).fetchone()
    if not item:
        raise HTTPException(404)
    return Campaign.model_validate(item["report"])


def guard_publication(conn: Connection, config: Settings) -> None:
    if config.inference == "simulation":
        return
    row = conn.execute(
        """
        SELECT report FROM campaigns c JOIN accepted_campaigns a USING(tenant_id,evidence)
        WHERE report->>'digest'=%s AND report->>'model'=%s ORDER BY a.created_at DESC LIMIT 1
    """,
        (config.local_digest, config.local_model),
    ).fetchone()
    if not row or not Campaign.model_validate(row["report"]).eligible():
        raise HTTPException(409)


def cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def encode(item: Campaign, fmt: str) -> str:
    if fmt == "json":
        return item.model_dump_json(indent=2)
    rows = [
        {**item.model_dump(mode="json", exclude={"arms"}), **arm.model_dump(mode="json")}
        for arm in item.arms
    ]
    if fmt == "csv":
        buf = StringIO(newline="")
        writer = csv.writer(buf)
        writer.writerow(rows[0].keys())
        for row in rows:
            writer.writerow([cell(v) for v in row.values()])
        return buf.getvalue()
    lines = ["# AgentForge · " + item.version]
    for row in rows:
        lines.extend(["", "## " + str(row["strategy"]), ""])
        lines.extend(
            f"- {name} · {value if value is not None else '—'}" for name, value in row.items()
        )
    return "\n".join(lines)


def campaign_routes(config: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/campaigns")

    @router.get("")
    def list_campaigns(request: Request, response: Response) -> list[CampaignReview]:
        response.headers["Cache-Control"] = "private, no-store"
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            rows = conn.execute("""
                SELECT report,a.evidence IS NOT NULL AS published FROM campaigns c
                LEFT JOIN accepted_campaigns a USING(tenant_id,evidence)
                ORDER BY report->>'updated' DESC LIMIT 100
            """)
            result = []
            for row in rows:
                report = Campaign.model_validate(row["report"])
                result.append(
                    CampaignReview(campaign=report, eligible=report.eligible(), published=row["published"])
                )
            return result

    @router.get("/{identifier}/compare")
    def compare(request: Request, identifier: Hash, baseline: Hash) -> dict[str, str]:
        with local_scope(config) as conn:
            authorize(conn, config, request, "read")
            try:
                verdict = regression(fetch(conn, baseline), fetch(conn, identifier))
            except ValueError as exc:
                raise HTTPException(422) from exc
            return {"verdict": verdict}

    @router.get("/{identifier}/export")
    def export(
        request: Request, identifier: Hash, format: Literal["md", "json", "csv"]
    ) -> Response:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "audit")
            body = encode(fetch(conn, identifier), format)
            if authorize(conn, config, request, "audit") != actor:
                raise HTTPException(403)
            return Response(
                body,
                media_type={"md": "text/markdown", "json": "application/json", "csv": "text/csv"}[
                    format
                ],
                headers={
                    "Content-Disposition": f'attachment; filename="campaign.{format}"',
                    "Cache-Control": "private, no-store",
                },
            )

    @router.post("/{identifier}/publish", status_code=204)
    def publish(request: Request, identifier: Hash) -> Response:
        with local_scope(config) as conn:
            actor = authorize(conn, config, request, "publish")
            item = fetch(conn, identifier)
            if not item.eligible():
                raise HTTPException(409)
            other = conn.execute(
                """
                SELECT report FROM campaigns c JOIN accepted_campaigns a USING(tenant_id,evidence)
                WHERE report->>'dataset'=%s AND report->>'digest'=%s AND c.evidence<>%s
                ORDER BY a.created_at DESC LIMIT 1
            """,
                (item.dataset, item.digest, item.evidence),
            ).fetchone()
            if other and regression(Campaign.model_validate(other["report"]), item) not in {
                "tie",
                "improved",
            }:
                raise HTTPException(409)
            conn.execute(
                "INSERT INTO accepted_campaigns(tenant_id,evidence,actor) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
                (actor.tenant_id, identifier, actor.user_id),
            )
            return Response(status_code=204)

    return router
