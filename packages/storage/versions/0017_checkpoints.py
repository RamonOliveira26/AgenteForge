"""Lineage, checkpoint compatibility and dedicated schema."""

from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    op.execute("""
        CREATE SCHEMA forge_checkpoint;
        REVOKE ALL ON SCHEMA forge_checkpoint FROM PUBLIC;
        ALTER TABLE runs ADD COLUMN checkpoint_schema integer NOT NULL DEFAULT 1;
        ALTER TABLE runs ADD COLUMN parent_id uuid;
        ALTER TABLE runs ADD FOREIGN KEY (tenant_id,parent_id) REFERENCES runs;
        ALTER TABLE runs ADD CONSTRAINT distinct_parent CHECK(parent_id IS NULL OR parent_id<>id);
    """)


def downgrade() -> None:
    op.execute(
        "ALTER TABLE runs DROP COLUMN checkpoint_schema,DROP COLUMN parent_id; DROP SCHEMA forge_checkpoint CASCADE"
    )
