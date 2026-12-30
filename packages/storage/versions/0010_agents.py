"""Agent drafts with archived lookup and stable pagination."""
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE agents (
            sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            tenant_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            owner uuid NOT NULL,
            state text NOT NULL DEFAULT 'draft' CHECK (state IN ('draft','archived')),
            revision integer NOT NULL DEFAULT 1 CHECK (revision>0),
            draft jsonb NOT NULL CHECK (jsonb_typeof(draft->'name')='string'),
            PRIMARY KEY (tenant_id,id),
            FOREIGN KEY (tenant_id,owner) REFERENCES memberships
        );
        CREATE UNIQUE INDEX agent_name ON agents (tenant_id,lower(draft->>'name'));
        ALTER TABLE agents ENABLE ROW LEVEL SECURITY;
        ALTER TABLE agents FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_agents ON agents FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(draft,state,revision) ON agents TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE agents")
