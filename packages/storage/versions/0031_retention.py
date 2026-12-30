"""Private retention ledger and shared, tenant-local objects."""

from alembic import op

revision = "0031"
down_revision = "0030"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE deletion_log(
            tenant_id uuid NOT NULL REFERENCES organizations,run_id uuid NOT NULL,
            removed_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY(tenant_id,run_id)
        );
        CREATE TABLE retained_objects(
            tenant_id uuid NOT NULL REFERENCES organizations,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            kind text NOT NULL CHECK(kind IN ('file','copy','cache','index')),
            expires_at timestamptz NOT NULL, pending boolean NOT NULL DEFAULT false,
            PRIMARY KEY(tenant_id,id)
        );
        CREATE TABLE retained_refs(
            tenant_id uuid NOT NULL,run_id uuid NOT NULL,id uuid NOT NULL,
            PRIMARY KEY(tenant_id,run_id,id),
            FOREIGN KEY(tenant_id,id) REFERENCES retained_objects,
            FOREIGN KEY(tenant_id,run_id) REFERENCES runs ON DELETE CASCADE
        );
        REVOKE ALL ON deletion_log,retained_objects,retained_refs FROM PUBLIC,forge_app;
        CREATE FUNCTION reject_removed_run() RETURNS trigger
          LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        BEGIN
          IF EXISTS(SELECT 1 FROM public.deletion_log WHERE tenant_id=NEW.tenant_id AND run_id=NEW.id) THEN
            RAISE EXCEPTION 'Erased run';
          END IF;
          RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION reject_removed_run() FROM PUBLIC;
        CREATE TRIGGER no_resurrection BEFORE INSERT ON runs FOR EACH ROW EXECUTE FUNCTION reject_removed_run();
        CREATE FUNCTION check_retained_ref() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS(SELECT 1 FROM retained_objects WHERE tenant_id=NEW.tenant_id AND id=NEW.id AND NOT pending FOR SHARE) THEN
                RAISE EXCEPTION 'Expired object';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER open_objects BEFORE INSERT OR UPDATE ON retained_refs FOR EACH ROW EXECUTE FUNCTION check_retained_ref();
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER no_resurrection ON runs; DROP FUNCTION reject_removed_run(); DROP TABLE retained_refs, retained_objects, deletion_log; DROP FUNCTION check_retained_ref()"
    )
