"""Expand run lifecycle metadata. The previous application ignores this column."""

from alembic import op

revision = "0032"
down_revision = "0031"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE runs ADD COLUMN finished_at timestamptz;
        CREATE FUNCTION timestamp_terminal() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.state IN ('succeeded','failed','expired','cancelled') AND NEW.finished_at IS NULL THEN
                NEW.finished_at:=clock_timestamp();
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER record_terminal BEFORE INSERT OR UPDATE OF state ON runs
          FOR EACH ROW EXECUTE FUNCTION timestamp_terminal();
        GRANT SELECT ON alembic_version TO forge_app;
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER record_terminal ON runs; DROP FUNCTION timestamp_terminal(); ALTER TABLE runs DROP COLUMN finished_at; REVOKE SELECT ON alembic_version FROM forge_app"
    )
