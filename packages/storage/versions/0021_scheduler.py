"""Tenant scheduling, shared inference slots and queue metrics."""

from alembic import op

revision = "0021"
down_revision = "0020"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE scheduling(
            tenant_id uuid PRIMARY KEY REFERENCES organizations,
            last_turn timestamptz NOT NULL DEFAULT '-infinity',
            backlog int NOT NULL DEFAULT 20 CHECK(backlog BETWEEN 1 AND 5000),
            concurrency int NOT NULL DEFAULT 2 CHECK(concurrency BETWEEN 1 AND 32)
        );
        INSERT INTO scheduling(tenant_id) SELECT id FROM organizations;

        ALTER TABLE scheduling ENABLE ROW LEVEL SECURITY;
        ALTER TABLE scheduling FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_scheduling ON scheduling FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT ON scheduling TO forge_app;
        CREATE FUNCTION enroll_scheduler() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO scheduling(tenant_id) VALUES(NEW.id);
            RETURN NEW;
        END $$;
        CREATE TRIGGER enroll AFTER INSERT ON organizations FOR EACH ROW EXECUTE FUNCTION enroll_scheduler();
        CREATE FUNCTION scheduler_turn() RETURNS uuid
          LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE target uuid;
        BEGIN
          SELECT s.tenant_id INTO target FROM public.scheduling s
          JOIN public.organizations o ON o.id=s.tenant_id AND o.status='active'
          WHERE EXISTS(SELECT 1 FROM public.runs r
            JOIN public.run_controls c ON c.tenant_id=r.tenant_id AND c.run_id=r.id
            LEFT JOIN public.worker_leases l ON l.tenant_id=r.tenant_id AND l.run_id=r.id
            WHERE r.tenant_id=s.tenant_id AND (
              r.state='queued' OR (r.state='retry_wait' AND c.wake_at<=clock_timestamp())
              OR (r.state='running' AND l.expires_at<=clock_timestamp())))
          ORDER BY s.last_turn,s.tenant_id LIMIT 1 FOR UPDATE OF s SKIP LOCKED;
          UPDATE public.scheduling SET last_turn=clock_timestamp() WHERE tenant_id=target;
          RETURN target;
        END $$;
        CREATE FUNCTION slot_available(model text) RETURNS boolean
          LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE org uuid:=nullif(current_setting('agentforge.tenant_id',true),'')::uuid;
        BEGIN
          IF model NOT IN ('simulation','ollama') THEN RETURN false; END IF;
          PERFORM pg_advisory_xact_lock(820448);
          RETURN (SELECT count(*) FROM public.runs WHERE state='running') <
                   CASE WHEN model='ollama' THEN 1 ELSE 4 END
             AND (SELECT count(*) FROM public.runs WHERE state='running' AND tenant_id=org) <
                 (SELECT concurrency FROM public.scheduling WHERE tenant_id=org);
        END $$;
        REVOKE ALL ON FUNCTION scheduler_turn(),slot_available(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION scheduler_turn(),slot_available(text) TO forge_app;
        CREATE INDEX live_states ON runs(tenant_id,state,created_at)
          WHERE state IN ('queued','retry_wait','running');
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER enroll ON organizations; DROP FUNCTION enroll_scheduler(); DROP INDEX live_states; DROP FUNCTION slot_available(text),scheduler_turn(); DROP TABLE scheduling"
    )
