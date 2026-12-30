"""Keep one original admission context across outbox generations."""

from alembic import op

revision = "0029"
down_revision = "0028"


def upgrade() -> None:
    op.execute("""

        CREATE TABLE run_traces (
            tenant_id uuid NOT NULL,run_id uuid NOT NULL,
            traceparent text NOT NULL CHECK(traceparent ~ '^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$'),
            PRIMARY KEY(tenant_id,run_id),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs(tenant_id,id) ON DELETE CASCADE
        );
        ALTER TABLE run_traces ENABLE ROW LEVEL SECURITY;
        ALTER TABLE run_traces FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_run_traces ON run_traces FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON run_traces TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE run_traces")
