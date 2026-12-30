"""Published capability contracts and emergency revocation."""

from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE capabilities(
            tenant_id uuid NOT NULL REFERENCES organizations,
            name text NOT NULL, version int NOT NULL CHECK(version>0),
            definition jsonb NOT NULL,
            PRIMARY KEY(tenant_id,name,version)
        );
        CREATE TABLE revoked_tools(
            tenant_id uuid NOT NULL,name text NOT NULL, version int NOT NULL,
            actor uuid NOT NULL, revoked_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY(tenant_id,name,version),
            FOREIGN KEY(tenant_id,actor) REFERENCES memberships,
            FOREIGN KEY(tenant_id,name,version) REFERENCES capabilities
        );
        CREATE TABLE workflow_tools(
            tenant_id uuid NOT NULL,workflow_version_id uuid NOT NULL,
            name text NOT NULL, version int NOT NULL,
            PRIMARY KEY(tenant_id,workflow_version_id,name),
            FOREIGN KEY(tenant_id,workflow_version_id) REFERENCES workflow_versions,
            FOREIGN KEY(tenant_id,name,version) REFERENCES capabilities
        );
        ALTER TABLE capabilities ENABLE ROW LEVEL SECURITY;
        ALTER TABLE capabilities FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_capabilities ON capabilities FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON capabilities TO forge_app;

        ALTER TABLE revoked_tools ENABLE ROW LEVEL SECURITY;
        ALTER TABLE revoked_tools FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_revoked_tools ON revoked_tools FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON revoked_tools TO forge_app;

        ALTER TABLE workflow_tools ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workflow_tools FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_workflow_tools ON workflow_tools FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON workflow_tools TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE workflow_tools,revoked_tools,capabilities")
