"""Cancellation control separated from the run lease."""

from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE run_controls(
            tenant_id uuid NOT NULL,
            run_id uuid NOT NULL,
            deadline timestamptz NOT NULL DEFAULT now()+interval '5 minutes',
            cancelled boolean NOT NULL DEFAULT false,
            wake_at timestamptz,
            calls int NOT NULL DEFAULT 0,
            tokens bigint NOT NULL DEFAULT 0,
            hops int NOT NULL DEFAULT 0,
            PRIMARY KEY(tenant_id,run_id),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs
        );
        INSERT INTO run_controls(tenant_id,run_id) SELECT tenant_id,id FROM runs;

        ALTER TABLE run_controls ENABLE ROW LEVEL SECURITY;
        ALTER TABLE run_controls FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_run_controls ON run_controls FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(cancelled,wake_at,calls,tokens,hops) ON run_controls TO forge_app;
        CREATE FUNCTION init_limits() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
           INSERT INTO run_controls(tenant_id,run_id) VALUES(NEW.tenant_id,NEW.id);
           RETURN NEW;
        END $$;
        CREATE TRIGGER run_control AFTER INSERT ON runs
            FOR EACH ROW EXECUTE FUNCTION init_limits();

    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER run_control ON runs; DROP FUNCTION init_limits(); DROP TABLE run_controls"
    )
