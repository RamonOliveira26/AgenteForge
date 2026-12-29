"""Identity, tenant membership and groups. Runtime access is a separate login."""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE organizations ADD COLUMN status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active','disabled'));
    CREATE TABLE users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        issuer text NOT NULL,
        subject text NOT NULL,
        status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
        UNIQUE(issuer,subject)
    );
    CREATE TABLE memberships (
        tenant_id uuid NOT NULL REFERENCES organizations,
        user_id uuid NOT NULL REFERENCES users,
        status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
        roles text[] NOT NULL CHECK (cardinality(roles)>0 AND roles <@
           ARRAY['Admin','Builder','Operator','Approver','Auditor','Viewer']::text[]),
        PRIMARY KEY (tenant_id,user_id)
    );
    CREATE TABLE groups (
        tenant_id uuid NOT NULL REFERENCES organizations,
        id uuid NOT NULL DEFAULT gen_random_uuid(),
        name text NOT NULL,
        PRIMARY KEY (tenant_id,id),
        UNIQUE (tenant_id,name)
    );
    CREATE TABLE group_members (
        tenant_id uuid NOT NULL,
        group_id uuid NOT NULL,
        user_id uuid NOT NULL,
        PRIMARY KEY (tenant_id,group_id,user_id),
        FOREIGN KEY (tenant_id,group_id) REFERENCES groups,
        FOREIGN KEY (tenant_id,user_id) REFERENCES memberships
    );
    INSERT INTO organizations (name) VALUES ('Boreal') ON CONFLICT DO NOTHING;
    INSERT INTO users (issuer,subject)
        SELECT 'urn:agentforge:lab', 'owner-' || lower(name) FROM organizations;
    INSERT INTO memberships (tenant_id,user_id,roles)
        SELECT o.id,u.id,ARRAY['Admin'] FROM organizations o
        JOIN users u ON u.subject='owner-' || lower(o.name);
    CREATE FUNCTION guard_admin() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.status='active' AND 'Admin'=ANY(OLD.roles) THEN
            PERFORM 1 FROM organizations WHERE id=OLD.tenant_id FOR UPDATE;
            IF NOT EXISTS (
                SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id
                WHERE m.tenant_id=OLD.tenant_id AND m.status='active'
                  AND u.status='active' AND 'Admin'=ANY(m.roles)
            ) THEN
                RAISE EXCEPTION 'Tenant requires an active administrator'
                    USING ERRCODE='23514';
            END IF;
        END IF;
        RETURN NULL;
    END $$;
    CREATE TRIGGER memberships_guard AFTER DELETE OR UPDATE ON memberships
        FOR EACH ROW EXECUTE FUNCTION guard_admin();
    CREATE FUNCTION disable_members() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.status='disabled' THEN
            UPDATE memberships SET status='disabled' WHERE user_id=NEW.id;
        END IF;
        RETURN NEW;
    END $$;
    CREATE TRIGGER users_guard AFTER UPDATE OF status ON users
        FOR EACH ROW EXECUTE FUNCTION disable_members();
    CREATE ROLE forge_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    REVOKE CREATE ON SCHEMA public FROM PUBLIC;
    GRANT USAGE ON SCHEMA public TO forge_app;
    GRANT SELECT ON organizations,users,memberships,groups,group_members,
        workflow_versions,incidents,runs,events TO forge_app;
    GRANT INSERT,UPDATE ON runs TO forge_app;
    GRANT INSERT ON events TO forge_app;
    """)


def downgrade() -> None:
    op.execute("""
    DROP OWNED BY forge_app;
    DROP ROLE forge_app;
    DROP TABLE group_members,groups,memberships,users;
    DROP FUNCTION guard_admin(),disable_members();
    ALTER TABLE organizations DROP COLUMN status;
    """)
