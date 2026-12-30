"""Source revocation independent of stored incident history."""

from alembic import op

revision = "0023"
down_revision = "0022"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE revoked_sources(
            tenant_id uuid NOT NULL, incident_id text NOT NULL, source_id text NOT NULL,
            revoked_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY(tenant_id,incident_id,source_id),
            FOREIGN KEY(tenant_id,incident_id) REFERENCES incidents
        );
        ALTER TABLE revoked_sources ENABLE ROW LEVEL SECURITY;
        ALTER TABLE revoked_sources FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_revoked_sources ON revoked_sources FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON revoked_sources TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE revoked_sources")
