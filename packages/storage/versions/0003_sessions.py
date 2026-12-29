"""Short lived OAuth flows and server-side sessions."""
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE login_attempts (
            id text PRIMARY KEY, nonce text NOT NULL, verifier text NOT NULL,
            expires_at timestamptz NOT NULL DEFAULT now()+interval '5 minutes'
        );
        CREATE TABLE web_sessions (
            id text PRIMARY KEY, issuer text NOT NULL, subject text NOT NULL,
            expires_at timestamptz NOT NULL DEFAULT now()+interval '30 minutes'
        );
        CREATE INDEX sessions_expiration ON web_sessions(expires_at);
        GRANT INSERT,SELECT,DELETE ON login_attempts,web_sessions TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE web_sessions,login_attempts")
