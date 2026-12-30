from typing import Any, Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict

from packages.core.tracing import span
from packages.models.base import GenerationError
from packages.storage.catalog import resolve
from packages.storage.usage import Connection
from packages.tools.catalog import check


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipt: UUID
    state: Literal["created", "compensated"]


@span("tool.ticket")
def request_ticket(
    row: dict[str, Any], operation: Literal["create", "lookup", "compensate"] = "create"
) -> Confirmation:
    if (
        row["status"] != "approved"
        or not row["decided_by"]
        or row["requester"] == row["decided_by"]
    ):
        raise PermissionError("Approval required")
    if operation not in {"create", "lookup", "compensate"}:
        raise ValueError("Unknown simulator operation")
    payload = {"approval": str(row["id"]), "digest": row["digest"]}
    with httpx.Client(
        base_url="http://tickets:8121", timeout=3, trust_env=False, follow_redirects=False
    ) as client:
        try:

            def call(route: str) -> Confirmation:
                with client.stream("POST", "/" + route, json=payload) as response:
                    if response.status_code == 409:
                        raise GenerationError("policy")
                    response.raise_for_status()
                    if response.headers.get("content-encoding", "identity") != "identity":
                        raise GenerationError("invalid_json")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if len(body) + len(chunk) > 512:
                            raise GenerationError("invalid_json")
                        body.extend(chunk)
                    return Confirmation.model_validate_json(bytes(body))

            try:
                result = call(operation)
            except httpx.TransportError:
                result = call("lookup")
            if operation == "compensate" and result.state != "compensated":
                raise GenerationError("unavailable")
            return result
        except httpx.HTTPError:
            raise GenerationError("unavailable") from None


def reconcile_ticket(conn: Connection, row: dict[str, Any]) -> Confirmation:
    try:
        pinned = resolve(conn, row["tenant_id"], row["workflow_version_id"], "ticket")
        authorization = (
            {"ticket:write"} if row["status"] == "approved" and row["decided_by"] else set()
        )
        check(
            pinned,
            user=authorization,
            tenant={"ticket:write"},
            agent={"ticket:write"},
            revoked=False,
            approved=True,
        )
        import json

        pinned.validate_input(json.dumps(row["args"]).encode())
    except (PermissionError, ValueError):
        raise GenerationError("policy") from None
    result = request_ticket(row)
    saved = conn.execute(
        """
        INSERT INTO ticket_receipts(tenant_id,approval_id,receipt,status)
        VALUES(%s,%s,%s,%s) ON CONFLICT(tenant_id,approval_id)
        DO UPDATE SET status=EXCLUDED.status WHERE ticket_receipts.receipt=EXCLUDED.receipt
        RETURNING receipt
    """,
        (row["tenant_id"], row["id"], result.receipt, result.state),
    ).fetchone()
    if not saved:
        raise GenerationError("policy")
    return result
