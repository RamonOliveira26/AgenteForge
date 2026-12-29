"""Tenant-owned incidents, immutable workflow identifiers and run histories."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE organizations (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name text NOT NULL UNIQUE
    );
    CREATE TABLE incidents (
        tenant_id uuid NOT NULL REFERENCES organizations,
        incident_id text NOT NULL,
        title text NOT NULL,
        observed_at timestamptz NOT NULL,
        seed integer NOT NULL,
        sources jsonb NOT NULL,
        PRIMARY KEY (tenant_id, incident_id)
    );
    CREATE TABLE workflow_versions (
        tenant_id uuid NOT NULL REFERENCES organizations,
        id uuid NOT NULL DEFAULT gen_random_uuid(),
        name text NOT NULL,
        revision integer NOT NULL,
        PRIMARY KEY (tenant_id, id),
        UNIQUE (tenant_id, name, revision)
    );
    CREATE TABLE runs (
        tenant_id uuid NOT NULL REFERENCES organizations,
        id uuid NOT NULL DEFAULT gen_random_uuid(),
        workflow_version_id uuid NOT NULL,
        incident_id text NOT NULL,
        strategy text NOT NULL CHECK (strategy IN ('single','multi')),
        state text NOT NULL DEFAULT 'queued' CHECK (state IN (
            'queued','running','waiting_approval','retry_wait',
            'succeeded','failed','cancelled','expired')),
        version integer NOT NULL DEFAULT 1 CHECK (version > 0),
        created_at timestamptz NOT NULL DEFAULT now(),
        key text NOT NULL,
        body_hash text NOT NULL,
        PRIMARY KEY (tenant_id, id),
        FOREIGN KEY (tenant_id, incident_id) REFERENCES incidents,
        FOREIGN KEY (tenant_id, workflow_version_id) REFERENCES workflow_versions,
        UNIQUE (tenant_id, key)
    );
    CREATE INDEX runs_pending ON runs (created_at, id) WHERE state = 'queued';
    CREATE TABLE events (
        tenant_id uuid NOT NULL,
        run_id uuid NOT NULL,
        sequence bigint NOT NULL CHECK (sequence > 0),
        kind text NOT NULL,
        occurred_at timestamptz NOT NULL DEFAULT now(),
        payload jsonb NOT NULL DEFAULT '{}',
        PRIMARY KEY (tenant_id, run_id, sequence),
        FOREIGN KEY (tenant_id, run_id) REFERENCES runs
    )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE events, runs, workflow_versions, incidents, organizations")
