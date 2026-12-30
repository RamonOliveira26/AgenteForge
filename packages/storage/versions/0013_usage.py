"""Tenant pricing revisions and immutable metering."""

from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE price_book (
            tenant_id uuid NOT NULL REFERENCES organizations,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            provider text NOT NULL,
            model text NOT NULL,
            valid_from timestamptz NOT NULL,
            source text NOT NULL,
            currency text NOT NULL CHECK(currency ~ '^[A-Z]{3}$'),
            input_rate numeric(24,12) NOT NULL CHECK(input_rate>=0),
            output_rate numeric(24,12) NOT NULL CHECK(output_rate>=0),
            PRIMARY KEY(tenant_id,id),
            UNIQUE(tenant_id,provider,model,valid_from)
        );
        ALTER TABLE price_book ENABLE ROW LEVEL SECURITY;
        ALTER TABLE price_book FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_price_book ON price_book FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT ON price_book TO forge_app;
        CREATE TABLE usage_entries (
            tenant_id uuid NOT NULL,
            run_id uuid NOT NULL,
            step text NOT NULL,
            provider text NOT NULL,
            model text NOT NULL,
            attempt uuid NOT NULL,
            kind text NOT NULL CHECK(kind IN ('input','output','infra')),
            quantity bigint CHECK(quantity>=0),
            measurement text NOT NULL CHECK(measurement IN ('measured','estimated','unavailable','local')),
            amount numeric(36,18) CHECK(amount>=0),
            currency text CHECK(currency ~ '^[A-Z]{3}$'),
            price_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK((amount IS NULL)=(currency IS NULL)),
            PRIMARY KEY(tenant_id,attempt,kind),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs,
            FOREIGN KEY(tenant_id,price_id) REFERENCES price_book
        );
        CREATE INDEX usage_run ON usage_entries(tenant_id,run_id);
        ALTER TABLE usage_entries ENABLE ROW LEVEL SECURITY;
        ALTER TABLE usage_entries FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_usage_entries ON usage_entries FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON usage_entries TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE usage_entries,price_book")
