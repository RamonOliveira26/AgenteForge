"""Transaction-local row security for the runtime role."""
from alembic import op

revision = "0005"
down_revision = "0004"
TABLES = ("memberships", "groups", "group_members", "incidents", "workflow_versions", "runs", "events")
CONTEXT = "nullif(current_setting('agentforge.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.lab_tenant() RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
          SELECT id FROM public.organizations WHERE name='Aurora' AND status='active'
        $$;
        REVOKE ALL ON FUNCTION public.lab_tenant() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.lab_tenant() TO forge_app;
        ALTER ROLE forge_app NOSUPERUSER NOBYPASSRLS NOINHERIT;
    """)
    policies = {name: f"tenant_id = {CONTEXT}" for name in TABLES}
    policies["organizations"] = f"id = {CONTEXT}"
    policies["users"] = "EXISTS (SELECT FROM memberships m WHERE m.user_id=users.id)"
    for name, predicate in policies.items():
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_boundary ON {name} FOR ALL TO forge_app "
                   f"USING ({predicate}) WITH CHECK ({predicate})")


def downgrade() -> None:
    for name in (*TABLES, "organizations", "users"):
        op.execute(f"DROP POLICY tenant_boundary ON {name}")
        op.execute(f"ALTER TABLE {name} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION public.lab_tenant()")
