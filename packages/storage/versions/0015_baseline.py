"""Pin the published baseline to its immutable workflow."""

from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE baseline_versions (
            tenant_id uuid NOT NULL,
            workflow_id uuid NOT NULL,
            version_id uuid NOT NULL,
            PRIMARY KEY(tenant_id,workflow_id),
            FOREIGN KEY(tenant_id,workflow_id) REFERENCES workflow_versions,
            FOREIGN KEY(tenant_id,version_id) REFERENCES agent_versions
        );
        ALTER TABLE baseline_versions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE baseline_versions FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_baseline_versions ON baseline_versions FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT ON baseline_versions TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE baseline_versions")
