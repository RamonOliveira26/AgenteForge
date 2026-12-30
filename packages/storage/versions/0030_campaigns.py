"""Offline campaign reports and gated publication."""

from alembic import op

revision = "0030"
down_revision = "0029"


def upgrade() -> None:
    op.execute("""

        CREATE TABLE campaigns(tenant_id uuid NOT NULL REFERENCES organizations,
            evidence text NOT NULL, report jsonb NOT NULL, PRIMARY KEY(tenant_id,evidence));
        ALTER TABLE campaigns ENABLE ROW LEVEL SECURITY;
        ALTER TABLE campaigns FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_campaigns ON campaigns FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT ON campaigns TO forge_app;
        CREATE TABLE accepted_campaigns(tenant_id uuid NOT NULL,evidence text NOT NULL,actor uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),PRIMARY KEY(tenant_id,evidence),
            FOREIGN KEY(tenant_id,evidence) REFERENCES campaigns);
        ALTER TABLE accepted_campaigns ENABLE ROW LEVEL SECURITY;
        ALTER TABLE accepted_campaigns FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_accepted_campaigns ON accepted_campaigns FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON accepted_campaigns TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE accepted_campaigns; DROP TABLE campaigns")
