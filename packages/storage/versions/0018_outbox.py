"""Durable run delivery and bounded failure metadata."""

from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE outbox (
            tenant_id uuid NOT NULL,
            run_id uuid NOT NULL,
            generation int NOT NULL,
            sent_at timestamptz,
            complete_at timestamptz,
            created_at timestamptz DEFAULT now() NOT NULL,
            PRIMARY KEY(tenant_id,run_id,generation),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs
        );
        INSERT INTO outbox(tenant_id,run_id,generation)
        SELECT tenant_id,id,version FROM runs WHERE state='queued';
        CREATE INDEX pending_delivery ON outbox(created_at) WHERE sent_at IS NULL;
        CREATE FUNCTION enqueue_run() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.state='queued' THEN
                INSERT INTO outbox(tenant_id,run_id,generation)
                    VALUES(NEW.tenant_id,NEW.id,NEW.version) ON CONFLICT DO NOTHING;
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER queue_work AFTER INSERT OR UPDATE OF state ON runs FOR EACH ROW EXECUTE FUNCTION enqueue_run();

        ALTER TABLE outbox ENABLE ROW LEVEL SECURITY;
        ALTER TABLE outbox FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_outbox ON outbox FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(sent_at,complete_at) ON outbox TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER queue_work ON runs; DROP FUNCTION enqueue_run(); DROP TABLE outbox")
