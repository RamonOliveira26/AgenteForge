"""Reconcile external receipts by approval reference."""

from alembic import op

revision = "0026"
down_revision = "0025"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ticket_receipts(
            tenant_id uuid NOT NULL,approval_id uuid NOT NULL,
            receipt uuid NOT NULL,status text NOT NULL CHECK(status IN ('created','compensated')),
            PRIMARY KEY(tenant_id,approval_id),
            UNIQUE(tenant_id,receipt),
            FOREIGN KEY(tenant_id,approval_id) REFERENCES approvals
        );
        ALTER TABLE ticket_receipts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ticket_receipts FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_ticket_receipts ON ticket_receipts FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(status) ON ticket_receipts TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE ticket_receipts")
