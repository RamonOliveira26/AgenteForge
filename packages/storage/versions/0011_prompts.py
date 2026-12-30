"""Append-only prompt revisions and typed example inputs."""
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE prompts (
            tenant_id uuid NOT NULL REFERENCES organizations,
            id uuid DEFAULT gen_random_uuid() NOT NULL,
            sequence bigint GENERATED ALWAYS AS IDENTITY,
            name text NOT NULL,
            revision int NOT NULL CHECK(revision>0),
            definition jsonb NOT NULL,
            created_at timestamptz DEFAULT now() NOT NULL,
            PRIMARY KEY(tenant_id,id),
            UNIQUE (tenant_id,name,revision)
        );
        ALTER TABLE prompts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE prompts FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_prompts ON prompts FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON prompts TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE prompts")
