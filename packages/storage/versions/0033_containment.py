"""Append-only emergency control history."""

from alembic import op

revision = "0033"
down_revision = "0032"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE emergency_controls(
            tenant_id uuid NOT NULL REFERENCES organizations,
            kind text NOT NULL CHECK(kind IN ('admission','ticket')),
            actor uuid NOT NULL,paused boolean NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            entry bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            FOREIGN KEY(tenant_id,actor) REFERENCES memberships
        );
        CREATE INDEX latest_control ON emergency_controls(tenant_id,kind,entry DESC);
        ALTER TABLE emergency_controls ENABLE ROW LEVEL SECURITY;
        ALTER TABLE emergency_controls FORCE ROW LEVEL SECURITY;
        CREATE POLICY see_controls ON emergency_controls FOR SELECT TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT ON emergency_controls TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE emergency_controls")
