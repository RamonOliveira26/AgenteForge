"""Lease ownership, monotonic fencing and recovery."""

from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE worker_leases (
            tenant_id uuid NOT NULL,
            run_id uuid NOT NULL,
            owner uuid NOT NULL,
            fence bigint NOT NULL CHECK(fence>0),
            attempts integer NOT NULL DEFAULT 1,
            expires_at timestamptz NOT NULL,
            heartbeat_at timestamptz NOT NULL,
            PRIMARY KEY(tenant_id,run_id),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs
        );
        ALTER TABLE worker_leases ENABLE ROW LEVEL SECURITY;
        ALTER TABLE worker_leases FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_worker_leases ON worker_leases FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(owner,fence,attempts,expires_at,heartbeat_at) ON worker_leases TO forge_app;
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        DECLARE policy_row record;
        BEGIN
            FOR policy_row IN SELECT tablename FROM pg_policies
                WHERE schemaname='forge_checkpoint' AND policyname='scoped_checkpoints'
            LOOP
                EXECUTE format($restore$
                    ALTER POLICY scoped_checkpoints ON forge_checkpoint.%I
                    WITH CHECK (split_part(thread_id,':',1)=current_setting('agentforge.tenant_id',true))
                $restore$,policy_row.tablename);
            END LOOP;
        END $$;
        DROP TABLE worker_leases;
    """)
