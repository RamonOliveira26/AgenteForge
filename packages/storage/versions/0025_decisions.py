"""Separate claimant and approver. Audit rejected decisions without persisting private notes."""

from alembic import op

revision = "0025"
down_revision = "0024"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE approvals ADD COLUMN decided_by uuid,ADD COLUMN reason text;
        ALTER TABLE approvals ADD FOREIGN KEY(tenant_id,decided_by) REFERENCES memberships;
        ALTER TABLE approvals ADD CONSTRAINT separation CHECK (decided_by IS NULL OR requester<>decided_by);
        GRANT UPDATE(status,decided_by,reason,version) ON approvals TO forge_app;
        GRANT UPDATE(deadline) ON run_controls TO forge_app;
        CREATE TABLE decision_log(
            tenant_id uuid NOT NULL,request_id uuid NOT NULL,
            actor uuid NOT NULL,verdict text NOT NULL CHECK(verdict IN
               ('approved','denied','expired','invalid','unauthorized','stale')),
            occurred_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY(tenant_id,request_id) REFERENCES approvals,
            FOREIGN KEY(tenant_id,actor) REFERENCES memberships
        );
        ALTER TABLE decision_log ENABLE ROW LEVEL SECURITY;
        ALTER TABLE decision_log FORCE ROW LEVEL SECURITY;
        CREATE POLICY own_decision_log ON decision_log FOR ALL TO forge_app
          USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
          WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
        GRANT SELECT,INSERT ON decision_log TO forge_app;
        CREATE FUNCTION audit_decision() RETURNS trigger
            LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        BEGIN
            INSERT INTO public.audit_log(tenant_id,actor,action,target,result,reason,version,correlation_id)
            VALUES(NEW.tenant_id,NEW.actor,'approval.decision',NEW.request_id,
                CASE WHEN NEW.verdict IN ('approved','denied') THEN 'accepted' ELSE 'rejected' END,
                NEW.verdict,1,coalesce(nullif(current_setting('agentforge.correlation_id',true),''),'worker'));
            RETURN NEW;
        END $$;
        CREATE TRIGGER decision_audit AFTER INSERT ON decision_log FOR EACH ROW EXECUTE FUNCTION audit_decision();
    """)


def downgrade() -> None:
    op.execute(
        "DROP TABLE decision_log; DROP FUNCTION audit_decision(); REVOKE UPDATE(deadline) ON run_controls FROM forge_app; ALTER TABLE approvals DROP COLUMN decided_by,DROP COLUMN reason"
    )
