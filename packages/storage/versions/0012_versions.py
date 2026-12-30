"""Publish immutable snapshots and pin runs separately from the live alias."""
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE agent_versions (
            tenant_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            agent_id uuid NOT NULL,
            prompt_id uuid NOT NULL,
            revision int NOT NULL,
            content jsonb NOT NULL,
            digest text NOT NULL CHECK(length(digest)=64),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY(tenant_id,id),
            FOREIGN KEY(tenant_id,agent_id) REFERENCES agents,
            FOREIGN KEY(tenant_id,prompt_id) REFERENCES prompts,
            UNIQUE(tenant_id,agent_id,revision),
            UNIQUE(tenant_id,agent_id,id)
        );
        ALTER TABLE agent_versions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE agent_versions FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_agent_versions ON agent_versions FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON agent_versions TO forge_app;
        CREATE TABLE agent_aliases (
            tenant_id uuid NOT NULL,
            agent_id uuid NOT NULL,
            version_id uuid NOT NULL,
            PRIMARY KEY(tenant_id,agent_id),
            FOREIGN KEY(tenant_id,agent_id,version_id) REFERENCES agent_versions(tenant_id,agent_id,id)
        );
        ALTER TABLE agent_aliases ENABLE ROW LEVEL SECURITY;
        ALTER TABLE agent_aliases FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_agent_aliases ON agent_aliases FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(version_id) ON agent_aliases TO forge_app;
        CREATE TABLE disabled_versions (
            tenant_id uuid NOT NULL,
            version_id uuid NOT NULL,
            reason text NOT NULL CHECK(length(reason)>0),
            PRIMARY KEY(tenant_id,version_id),
            FOREIGN KEY(tenant_id,version_id) REFERENCES agent_versions
        );
        ALTER TABLE disabled_versions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE disabled_versions FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_disabled_versions ON disabled_versions FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON disabled_versions TO forge_app;
        CREATE TABLE run_agents (
            tenant_id uuid NOT NULL,
            run_id uuid NOT NULL,
            version_id uuid NOT NULL,
            PRIMARY KEY(tenant_id,run_id,version_id),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs,
            FOREIGN KEY(tenant_id,version_id) REFERENCES agent_versions
        );
        ALTER TABLE run_agents ENABLE ROW LEVEL SECURITY;
        ALTER TABLE run_agents FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_run_agents ON run_agents FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON run_agents TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE run_agents,disabled_versions,agent_aliases,agent_versions")
