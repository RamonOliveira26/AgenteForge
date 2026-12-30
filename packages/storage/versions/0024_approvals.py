"""Pause only after recording the intended action and immutable report."""

from alembic import op

revision = "0024"
down_revision = "0023"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE runs ADD COLUMN request_ticket boolean NOT NULL DEFAULT false;
        CREATE TABLE approvals(
            tenant_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            run_id uuid NOT NULL,
            requester uuid NOT NULL,
            workflow_version_id uuid NOT NULL,
            digest text NOT NULL CHECK(length(digest)=64),
            args jsonb NOT NULL,
            report jsonb NOT NULL,
            risk text NOT NULL CHECK(risk='moderate'),
            justification text NOT NULL,
            status text NOT NULL DEFAULT 'waiting' CHECK(status IN ('waiting','approved','denied','expired','invalid')),
            version int NOT NULL DEFAULT 1,
            expires_at timestamptz NOT NULL DEFAULT now()+interval '30 minutes',
            PRIMARY KEY(tenant_id,id),
            UNIQUE(tenant_id,run_id),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs,
            FOREIGN KEY(tenant_id,requester) REFERENCES memberships,
            FOREIGN KEY(tenant_id,workflow_version_id) REFERENCES workflow_versions
        );
        ALTER TABLE approvals ENABLE ROW LEVEL SECURITY;
        ALTER TABLE approvals FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_approvals ON approvals FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON approvals TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE approvals; ALTER TABLE runs DROP COLUMN request_ticket")
