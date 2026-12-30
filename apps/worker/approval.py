from typing import Any

from psycopg.types.json import Jsonb

from apps.worker.gate import suspend
from packages.core.approvals import fingerprint
from packages.core.investigation import Report
from packages.core.runtime import Settings
from packages.storage.usage import Connection
from packages.tools.catalog import Ticket


def wait_for_action(
    conn: Connection, config: Settings, run: dict[str, Any], report: Report
) -> bool:
    if not run["request_ticket"] or report.finding == "insufficient_evidence":
        return False
    args = Ticket(incident_id=run["incident_id"], operation="request_reprocessing").model_dump()
    workflow = run["workflow_version_id"]
    key = (run["tenant_id"], run["id"])
    digest = fingerprint(args, workflow, run["id"])
    status = suspend(config, *key, run["lease"], digest)
    if status != "waiting":
        raise ValueError("Unexpected approval state")
    conn.execute(
        """
        INSERT INTO approvals(tenant_id,run_id,requester,workflow_version_id,digest,args,report,risk,justification)
        VALUES(%s,%s,%s,%s,%s,%s,%s,'moderate',%s) ON CONFLICT (tenant_id,run_id) DO NOTHING
    """,
        (
            *key,
            run["requested_by"],
            workflow,
            digest,
            Jsonb(args),
            Jsonb(report.model_dump()),
            "Request a simulated ticket after reviewing cited evidence.",
        ),
    )
    return True
