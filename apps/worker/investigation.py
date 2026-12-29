"""Lab only. One transaction owns selection, decisions and completion."""
from psycopg.errors import UndefinedTable
from psycopg.types.json import Jsonb

from packages.core.investigation import Investigator, Rules, Source
from packages.core.runtime import Settings, ready
from packages.storage.lab import connect


def consume(config: Settings, provider: Investigator) -> bool:
    with connect(config) as conn:
        run = conn.execute("""
            SELECT r.id, r.tenant_id, i.sources FROM runs r
            JOIN incidents i USING (tenant_id, incident_id)
            JOIN organizations o ON o.id=r.tenant_id
            WHERE r.state='queued' AND o.name='Aurora'
            ORDER BY r.created_at,r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED
        """).fetchone()
        if not run:
            return False
        key = (run["tenant_id"], run["id"])
        conn.execute("""
            UPDATE runs SET state='running',version=version+1 WHERE tenant_id=%s AND id=%s
        """, key)
        conn.execute("""
            INSERT INTO events (tenant_id,run_id,sequence,kind) VALUES (%s,%s,2,'running')
        """, key)
        report = provider.investigate([Source(**s) for s in run["sources"]])
        conn.execute("""
            INSERT INTO events (tenant_id,run_id,sequence,kind,payload)
            VALUES (%s,%s,3,'report',%s),(%s,%s,4,'succeeded','{}')
        """, (*key, Jsonb(report.model_dump()), *key))
        conn.execute("""
            UPDATE runs SET state='succeeded',version=version+1 WHERE tenant_id=%s AND id=%s
        """, key)
        return True


def tick(config: Settings) -> bool:
    if not ready(config):
        return False
    if config.profile == "lab" and config.local_demo:
        try:
            consume(config, Rules())
        except UndefinedTable:
            return False
    return True
