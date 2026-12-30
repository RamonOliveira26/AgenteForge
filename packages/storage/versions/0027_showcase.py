"""Allow scoped publication of reference investigators."""

from alembic import op

revision = "0027"
down_revision = "0026"


def upgrade() -> None:
    op.execute("""
        GRANT INSERT ON baseline_versions TO forge_app;
        CREATE TABLE run_sources (
            tenant_id uuid NOT NULL,run_id uuid NOT NULL,source_id text NOT NULL,digest text NOT NULL,
            PRIMARY KEY(tenant_id,run_id,source_id),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs
        );
        ALTER TABLE run_sources ENABLE ROW LEVEL SECURITY;
        ALTER TABLE run_sources FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_run_sources ON run_sources FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON run_sources TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE run_sources; REVOKE INSERT ON baseline_versions FROM forge_app")
