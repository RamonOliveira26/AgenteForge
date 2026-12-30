"""Serialize budget allocation across organization, agent, run and window."""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE budgets (
            tenant_id uuid PRIMARY KEY REFERENCES organizations,
            org_limit numeric NOT NULL CHECK(org_limit>=0),
            agent_limit numeric NOT NULL CHECK(agent_limit>=0),
            run_limit numeric NOT NULL CHECK(run_limit>=0),
            token_limit bigint NOT NULL CHECK(token_limit>0),
            currency text NOT NULL CHECK(currency ~ '^[A-Z]{3}$')
        );
        INSERT INTO budgets SELECT id,0,0,0,1000000,'USD' FROM organizations;

        ALTER TABLE budgets ENABLE ROW LEVEL SECURITY;
        ALTER TABLE budgets FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_budgets ON budgets FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT ON budgets TO forge_app;
        CREATE TABLE reservations (
            tenant_id uuid NOT NULL REFERENCES budgets,
            attempt uuid NOT NULL,
            run_id uuid NOT NULL,
            agent_id uuid NOT NULL,
            price_id uuid,
            starts_at timestamptz NOT NULL DEFAULT date_trunc('day',now(),'UTC'),
            expires_at timestamptz NOT NULL,
            ceiling numeric NOT NULL CHECK(ceiling>=0),
            tokens bigint NOT NULL CHECK(tokens>0),
            paid boolean NOT NULL,
            state text NOT NULL DEFAULT 'held' CHECK(state IN ('held','sent','pending','settled','cancelled')),
            actual numeric CHECK(actual>=0),
            actual_tokens bigint CHECK(actual_tokens>=0),
            PRIMARY KEY(tenant_id,attempt),
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs,
            FOREIGN KEY(tenant_id,agent_id) REFERENCES agents,
            FOREIGN KEY(tenant_id,price_id) REFERENCES price_book,
            CHECK(NOT paid OR price_id IS NOT NULL)
        );
        CREATE INDEX reservation_window ON reservations(tenant_id,starts_at);
        ALTER TABLE reservations ENABLE ROW LEVEL SECURITY;
        ALTER TABLE reservations FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_reservations ON reservations FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT,UPDATE(state,actual,actual_tokens) ON reservations TO forge_app;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE reservations,budgets")
