"""Workflow drafts and immutable graph definitions."""

from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE workflow_drafts (
            tenant_id uuid NOT NULL REFERENCES organizations,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            name text NOT NULL,
            revision integer NOT NULL DEFAULT 1,
            graph jsonb NOT NULL,
            PRIMARY KEY(tenant_id,id),
            UNIQUE(tenant_id,name),
            CHECK(name<>'lab')
        );
        ALTER TABLE workflow_drafts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workflow_drafts FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_workflow_drafts ON workflow_drafts FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(graph,revision) ON workflow_drafts TO forge_app;
        ALTER TABLE workflow_versions ADD COLUMN workflow_id uuid;
        ALTER TABLE workflow_versions ADD COLUMN graph jsonb;
        ALTER TABLE workflow_versions ADD COLUMN digest text;
        ALTER TABLE workflow_versions ADD FOREIGN KEY(tenant_id,workflow_id) REFERENCES workflow_drafts;
        GRANT INSERT ON workflow_versions TO forge_app;

    """)


def downgrade() -> None:
    op.execute(
        "REVOKE INSERT ON workflow_versions FROM forge_app; ALTER TABLE workflow_versions DROP COLUMN workflow_id,DROP COLUMN graph,DROP COLUMN digest; DROP TABLE workflow_drafts"
    )
