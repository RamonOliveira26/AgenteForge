"""Privileged entrypoint for a disposable lab database only."""
import json
import os
import re
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.types.json import Jsonb

from packages.core.campaigns import Campaign
from packages.core.runtime import Settings
from packages.storage.baseline import seed_baseline
from packages.storage.catalog import create, pin
from packages.storage.checkpoints import setup_checkpoints
from packages.storage.lab import connect, seed
from packages.tools.catalog import Registration


def migrate() -> None:
    if os.getenv("AF_PROFILE") in {"staging","production"}:
        from packages.storage.external import verify_schema
        verify_schema(os.environ["AF_DATABASE_URL"])
        return
    config = Settings()
    password = os.environ["AF_RUNTIME_PASSWORD"]
    if config.profile != "lab" or not config.database_url or not config.local_demo:
        raise RuntimeError("Local migration profile required")
    if not re.fullmatch("[a-f0-9]{64}", password):
        raise RuntimeError("Invalid application credentials")
    with psycopg.connect(config.database_url.get_secret_value(),autocommit=True) as gate:
        gate.execute("SET lock_timeout='90s'")
        gate.execute("SELECT pg_advisory_lock(762418,1)")
        _migrate(config,password)


def _migrate(config:Settings,password:str)->None:
    assert config.database_url
    command.upgrade(Config("alembic.ini"), "head")
    setup_checkpoints(config)
    with psycopg.connect(config.database_url.get_secret_value()) as conn:
        conn.execute(sql.SQL("ALTER ROLE forge_app PASSWORD {}").format(sql.Literal(password)))
        realm = Path("/run/forge-realm.json")
        if realm.exists():
            mapping = {"operator": ("Aurora","Operator"), "approver": ("Aurora","Approver"),
                       "viewer": ("Boreal","Viewer"), "admin": ("Aurora","Admin"),"auditor":("Aurora","Auditor")}
            for account in json.loads(realm.read_text())["users"]:
                tenant, role = mapping[account["username"]]
                issuer = "http://127.0.0.1:18180/realms/forge"
                conn.execute("INSERT INTO users(issuer,subject) VALUES(%s,%s) ON CONFLICT DO NOTHING",
                             (issuer, account["id"]))
                conn.execute("""
                    INSERT INTO memberships (tenant_id,user_id,roles)
                    SELECT o.id,u.id,ARRAY[%s]::text[] FROM organizations o CROSS JOIN users u
                    WHERE o.name=%s AND u.issuer=%s AND u.subject=%s ON CONFLICT DO NOTHING
                """, (role,tenant,issuer,account["id"]))
    org, version = seed(config)
    with connect(config) as db:
        seed_baseline(db,org,version)
        for path in sorted(Path("examples/results").glob("*.json")):
            report=Campaign.model_validate_json(path.read_bytes())
            db.execute("INSERT INTO campaigns(tenant_id,evidence,report) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
                       (org,report.evidence,Jsonb(report.model_dump(mode="json"))))
        if not db.execute("""
            SELECT 1 FROM workflow_tools WHERE tenant_id=%s AND workflow_version_id=%s AND name='ticket'
        """,(org,version)).fetchone():
            create(db,org,Registration(name="ticket",purpose="Request a simulated ticket after approval",timeout_ms=4500))
            pin(db,org,version,{"ticket"})
    print(f"Aurora {org} workflow {version}")


if __name__ == "__main__":
    migrate()
