"""Synthetic data for the explicitly enabled local profile."""
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from packages.core.runtime import Settings


def connect(config: Settings) -> psycopg.Connection[dict[str, Any]]:
    if not config.operational or config.database_url is None:
        raise PermissionError("Missing database or inactive profile")
    return psycopg.connect(config.database_url.get_secret_value(), row_factory=dict_row,
                           connect_timeout=3, options="-c statement_timeout=5000")


def seed(config: Settings) -> tuple[UUID, UUID]:
    if config.profile != "lab" or not config.local_demo:
        raise PermissionError("Synthetic fixtures require lab")
    source = Path("examples/incidents/lab.json")
    with connect(config) as conn:
        conn.execute("INSERT INTO organizations (name) VALUES ('Aurora') ON CONFLICT DO NOTHING")
        tenant = conn.execute("SELECT id FROM organizations WHERE name='Aurora'").fetchone()
        if tenant is None:
            raise RuntimeError("No lab tenant")
        tenant_id = tenant["id"]
        conn.execute("""
            INSERT INTO workflow_versions (tenant_id, name, revision)
            VALUES (%s, 'lab', 1) ON CONFLICT DO NOTHING
        """, (tenant_id,))
        version = conn.execute("""
            SELECT id FROM workflow_versions
            WHERE tenant_id=%s AND name='lab' AND revision=1
        """, (tenant_id,)).fetchone()
        if version is None:
            raise RuntimeError("No lab version")
        for case in json.loads(source.read_text(encoding="utf8")):
            conn.execute("""
                INSERT INTO incidents (tenant_id, incident_id, title, observed_at, seed, sources)
                VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT DO NOTHING
            """, (tenant_id, case["incident_id"], case["title"], case["observed_at"],
                  case["seed"], Jsonb(case["sources"])))
        return tenant_id, version["id"]


if __name__ == "__main__":
    org, flow = seed(Settings())
    print(json.dumps({"organization_id": str(org), "workflow_version_id": str(flow)}))
