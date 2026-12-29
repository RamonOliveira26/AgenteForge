"""Attach initiating users to durable work."""
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""
        INSERT INTO organizations (name) VALUES ('Aurora') ON CONFLICT DO NOTHING;
        INSERT INTO users (issuer,subject) VALUES ('urn:agentforge:lab','owner-aurora')
            ON CONFLICT DO NOTHING;
        INSERT INTO memberships (tenant_id,user_id,roles)
        SELECT o.id,u.id,ARRAY['Admin'] FROM organizations o CROSS JOIN users u
        WHERE o.name='Aurora' AND u.issuer='urn:agentforge:lab' AND u.subject='owner-aurora'
        AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.tenant_id=o.id);
        INSERT INTO users (issuer,subject) VALUES ('urn:agentforge:lab','operator');
        INSERT INTO memberships (tenant_id,user_id,roles)
        SELECT o.id,u.id,ARRAY['Operator'] FROM organizations o CROSS JOIN users u
        WHERE o.name='Aurora' AND u.issuer='urn:agentforge:lab' AND u.subject='operator';
        ALTER TABLE runs ADD COLUMN requested_by uuid;
        UPDATE runs SET requested_by=(SELECT id FROM users
            WHERE issuer='urn:agentforge:lab' AND subject='operator');
        ALTER TABLE runs ALTER COLUMN requested_by SET NOT NULL;
        ALTER TABLE runs ADD CONSTRAINT runs_membership
            FOREIGN KEY (tenant_id,requested_by) REFERENCES memberships;
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP COLUMN requested_by")
