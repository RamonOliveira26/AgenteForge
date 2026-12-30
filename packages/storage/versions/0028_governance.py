"""Audited lab token limits, no changes to monetary allowances."""

from alembic import op

revision = "0028"
down_revision = "0027"


def upgrade() -> None:
    op.execute("""
        GRANT UPDATE(token_limit) ON budgets TO forge_app;
        CREATE FUNCTION audit_budget() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        BEGIN
          IF current_setting('agentforge.actor',true) IS NOT NULL THEN
              INSERT INTO public.audit_log(tenant_id,actor,action,target,result,reason,version,correlation_id)
              VALUES(NEW.tenant_id,current_setting('agentforge.actor')::uuid,'budget.update',
                NEW.tenant_id,'accepted','token_limit',1,current_setting('agentforge.correlation_id'));
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER budget_change AFTER UPDATE OF token_limit ON budgets FOR EACH ROW EXECUTE FUNCTION audit_budget()
    """)


def downgrade() -> None:
    op.execute("""
        DROP TRIGGER budget_change ON budgets;
        DROP FUNCTION audit_budget();
        REVOKE UPDATE(token_limit) ON budgets FROM forge_app
    """)
