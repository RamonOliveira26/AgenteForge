"""24 hour idempotency window. Legacy requests keep their original identities."""
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE mutations (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL,
        actor uuid NOT NULL,
        operation text NOT NULL,
        key_hash text NOT NULL,
        body_hash text NOT NULL,
        response jsonb,
        expires_at timestamptz NOT NULL DEFAULT now()+interval '24 hours',
        FOREIGN KEY (tenant_id,actor) REFERENCES memberships,
        UNIQUE (tenant_id,actor,operation,key_hash)
    );
    INSERT INTO mutations(tenant_id,actor,operation,key_hash,body_hash,response,expires_at)
    SELECT tenant_id,requested_by,'run',encode(sha256(convert_to(key,'UTF8')),'hex'),body_hash,
        jsonb_build_object('id',id,'incident_id',incident_id,'workflow_version_id',workflow_version_id,
        'strategy',strategy,'state','queued','version',1,'created_at',created_at),created_at+interval '24 hours'
        FROM runs WHERE created_at>now()-interval '24 hours';
    ALTER TABLE mutations ENABLE ROW LEVEL SECURITY;
    ALTER TABLE mutations FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant_boundary ON mutations FOR ALL TO forge_app
        USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
        WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
    GRANT SELECT,INSERT,UPDATE ON mutations TO forge_app;
    CREATE INDEX mutations_expiry ON mutations(expires_at);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE mutations")
