"""Tenant-specific policies. Cleanup is a separate privileged job."""
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE retention_policies (
            tenant_id uuid PRIMARY KEY REFERENCES organizations,
            run_days smallint NOT NULL DEFAULT 30 CHECK(run_days BETWEEN 1 AND 3650),
            audit_days smallint NOT NULL DEFAULT 365 CHECK(audit_days BETWEEN 30 AND 3650),
            hold boolean NOT NULL DEFAULT false
        );
        INSERT INTO retention_policies(tenant_id) SELECT id FROM organizations;
        ALTER TABLE retention_policies ENABLE ROW LEVEL SECURITY;
        ALTER TABLE retention_policies FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_retention ON retention_policies FOR SELECT TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT ON retention_policies TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE retention_policies")
