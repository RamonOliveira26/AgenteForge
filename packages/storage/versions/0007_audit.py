"""Allowlisted transaction audit. The runtime has no direct write grant."""
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE audit_log (
        sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        tenant_id uuid NOT NULL REFERENCES organizations,
        actor uuid NOT NULL,
        action text NOT NULL,
        target uuid NOT NULL,
        result text NOT NULL,
        occurred_at timestamptz NOT NULL DEFAULT now(),
        reason text NOT NULL,
        correlation_id text NOT NULL,
        version integer NOT NULL
    );
    CREATE INDEX audit_tenant ON audit_log (tenant_id,sequence);
    ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
    ALTER TABLE audit_log FORCE ROW LEVEL SECURITY;
    CREATE POLICY visible_audit ON audit_log FOR SELECT TO forge_app
      USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid);
    GRANT SELECT ON audit_log TO forge_app;

    CREATE FUNCTION audit_change() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
        a uuid;
        t uuid;
        label text;
        outcome text := 'accepted';
        why text := 'authorized';
        rev integer := 1;
        correlation text := current_setting('agentforge.correlation_id',true);
    BEGIN
        IF TG_TABLE_NAME='member_changes' THEN
            a:=NEW.actor;
            t:=NEW.target;
            label:=CASE NEW.action WHEN 'invited' THEN 'member.invited'
                WHEN 'accepted' THEN 'member.accepted' WHEN 'roles' THEN 'member.roles'
                WHEN 'disabled' THEN 'member.disabled' ELSE 'member.changed' END;
        ELSE
            a:=NEW.requested_by;
            t:=NEW.id;
            rev:=NEW.version;
            label:='run.'||NEW.state;
            outcome:=NEW.state;
            IF NEW.state='cancelled' THEN why:='cancelled'; END IF;
        END IF;
        IF correlation IS NULL OR correlation !~ '^[0-9a-f]{32}$' THEN
            correlation:=replace(gen_random_uuid()::text,'-','');
        END IF;
        INSERT INTO public.audit_log (tenant_id,actor,target,action,result,reason,version,correlation_id)
          VALUES (NEW.tenant_id,a,t,label,outcome,why,rev,correlation);
        RETURN NEW;
    END $$;
    REVOKE ALL ON FUNCTION audit_change() FROM PUBLIC;
    CREATE TRIGGER record_member AFTER INSERT ON member_changes
        FOR EACH ROW EXECUTE FUNCTION audit_change();
    CREATE TRIGGER record_run AFTER INSERT OR UPDATE OF state ON runs
        FOR EACH ROW EXECUTE FUNCTION audit_change();
    """)


def downgrade() -> None:
    op.execute("""
        DROP TRIGGER record_run ON runs;
        DROP TRIGGER record_member ON member_changes;
        DROP FUNCTION audit_change();
        DROP TABLE audit_log;
    """)
