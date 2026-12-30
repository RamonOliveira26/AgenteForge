"""Use a dedicated connection per checkpoint scope. Never expose arbitrary thread IDs."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from packages.core.runtime import Settings
from packages.storage.leases import Lease

SCHEMA = 1


def thread(org: UUID, run: UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": f"{org}:{run}:v{SCHEMA}", "checkpoint_ns": ""}}


@contextmanager
def checkpoint_scope(
    config: Settings, org: UUID, run: UUID, lease: Lease | None = None
) -> Iterator[tuple[PostgresSaver, RunnableConfig]]:
    if not config.database_url or config.profile != "lab" or not config.local_demo:
        raise PermissionError("Not a local run")
    with psycopg.connect(
        config.database_url.get_secret_value(),
        autocommit=True,
        row_factory=dict_row,
        prepare_threshold=None,
        options="-c search_path=forge_checkpoint,pg_catalog",
    ) as conn:
        conn.execute("SELECT set_config('agentforge.tenant_id',%s,false)", (str(org),))
        if lease:
            if lease.run != run:
                raise PermissionError("Wrong worker lease")
            conn.execute("SELECT set_config('agentforge.lease',%s,false)",
                         (f"{lease.owner}:{lease.fence}",))
        row = conn.execute(
            "SELECT checkpoint_schema FROM public.runs WHERE tenant_id=%s AND id=%s", (org, run)
        ).fetchone()
        if not row:
            raise PermissionError("Unknown run")
        if row["checkpoint_schema"] != SCHEMA:
            raise ValueError("Unsupported checkpoint version")
        yield PostgresSaver(conn), thread(org, run)


def setup_checkpoints(config: Settings) -> None:
    if not config.database_url or config.profile != "lab" or not config.local_demo:
        raise PermissionError("Lab migrations only")
    with psycopg.connect(
        config.database_url.get_secret_value(),
        autocommit=True,
        row_factory=dict_row,
        prepare_threshold=None,
        options="-c search_path=forge_checkpoint,pg_catalog",
    ) as conn:
        PostgresSaver(conn).setup()
        with conn.transaction():
            conn.execute("""
                DO $$
                DECLARE
                    rel regclass;
                    condition text := 'split_part(thread_id,'':'',1) = current_setting(''agentforge.tenant_id'',true)';
                    fence text := $policy$
                        NOT EXISTS (SELECT 1 FROM public.worker_leases l
                            WHERE l.run_id::text=split_part(thread_id,':',2)
                            AND (l.expires_at<=clock_timestamp() OR
                                current_setting('agentforge.lease',true)
                                IS DISTINCT FROM l.owner::text || ':' || l.fence::text))
                    $policy$;
                BEGIN
                    FOREACH rel IN ARRAY ARRAY['checkpoints'::regclass, 'checkpoint_blobs'::regclass,
                                'checkpoint_writes'::regclass] LOOP
                        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY',rel);
                        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY',rel);
                        EXECUTE format('DROP POLICY IF EXISTS scoped_checkpoints ON %s',rel);
                        EXECUTE format('CREATE POLICY scoped_checkpoints ON %s FOR ALL TO forge_app USING (%s) WITH CHECK (%s AND %s)',
                                       rel,condition,condition,fence);
                        EXECUTE format('GRANT SELECT,INSERT,UPDATE ON %s TO forge_app',rel);
                    END LOOP;
                END $$;
                GRANT USAGE ON SCHEMA forge_checkpoint TO forge_app
            """)
