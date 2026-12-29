"""Tenant memberships, session selection and time-bounded invitations."""
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE web_sessions ADD COLUMN selected_tenant uuid REFERENCES organizations;
    CREATE TABLE invitations (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES organizations,
        creator uuid NOT NULL,
        subject text NOT NULL,
        roles text[] NOT NULL,
        token_hash text UNIQUE NOT NULL,
        expires_at timestamptz NOT NULL,
        accepted_at timestamptz,
        FOREIGN KEY (tenant_id, creator) REFERENCES memberships
    );
    CREATE TABLE member_changes (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        tenant_id uuid NOT NULL REFERENCES organizations,
        actor uuid NOT NULL,
        target uuid NOT NULL,
        action text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE FUNCTION my_tenants(handle text) RETURNS TABLE (id uuid, name text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
        SELECT o.id,o.name FROM public.web_sessions s
        JOIN public.users u ON u.issuer=s.issuer AND u.subject=s.subject
        JOIN public.memberships m ON m.user_id=u.id
        JOIN public.organizations o ON o.id=m.tenant_id
        WHERE s.id=handle AND s.expires_at>now() AND u.status='active'
            AND m.status='active' AND o.status='active'
        ORDER BY (o.id=s.selected_tenant) DESC NULLS LAST,o.name
        $$;
    REVOKE ALL ON FUNCTION my_tenants(text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION my_tenants(text) TO forge_app;
    GRANT UPDATE(selected_tenant) ON web_sessions TO forge_app;
    GRANT SELECT,INSERT,UPDATE(accepted_at) ON invitations TO forge_app;
    GRANT SELECT,INSERT ON member_changes TO forge_app;
    GRANT INSERT,UPDATE(status,roles) ON memberships TO forge_app;
    CREATE FUNCTION redeem_invitation(handle text, token text) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE
        identity_id uuid;
        ident text;
        invite public.invitations;
    BEGIN
        SELECT s.subject INTO ident FROM public.web_sessions s
            WHERE s.id=handle AND s.expires_at>now() AND s.issuer='http://127.0.0.1:18180/realms/forge';
        UPDATE public.invitations i SET accepted_at=now()
            WHERE i.token_hash=token AND i.subject=ident AND i.accepted_at IS NULL
              AND i.expires_at>clock_timestamp() RETURNING * INTO invite;
        IF NOT FOUND THEN RETURN NULL; END IF;
        INSERT INTO public.users (issuer, subject)
            VALUES ('http://127.0.0.1:18180/realms/forge',ident)
            ON CONFLICT DO NOTHING;
        SELECT u.id INTO STRICT identity_id FROM public.users u
            WHERE u.issuer='http://127.0.0.1:18180/realms/forge' AND u.subject=ident
              AND u.status='active';
        IF invite.creator=identity_id THEN RAISE EXCEPTION 'Self invitation denied'; END IF;
        INSERT INTO public.memberships(tenant_id,user_id,roles)
            VALUES (invite.tenant_id,identity_id,invite.roles);
        INSERT INTO public.member_changes(tenant_id,actor,target,action)
            VALUES(invite.tenant_id,identity_id,identity_id,'accepted');
        RETURN invite.tenant_id;
    END $$;
    REVOKE ALL ON FUNCTION redeem_invitation(text,text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION redeem_invitation(text,text) TO forge_app;
    """)
    for table in ("invitations", "member_changes"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_boundary ON {table} FOR ALL TO forge_app
            USING (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)
            WITH CHECK (tenant_id=nullif(current_setting('agentforge.tenant_id',true),'')::uuid)""")


def downgrade() -> None:
    op.execute("""
        DROP FUNCTION redeem_invitation(text,text),my_tenants(text);
        DROP TABLE member_changes,invitations;
        ALTER TABLE web_sessions DROP COLUMN selected_tenant;
        REVOKE INSERT,UPDATE(status,roles) ON memberships FROM forge_app;
    """)
