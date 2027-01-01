"""External schemas are provisioned independently. Never seed or alter identities here."""

import psycopg
from psycopg.conninfo import conninfo_to_dict


def verify_schema(uri: str) -> None:
    fields = conninfo_to_dict(uri)
    if (
        not uri.startswith("postgresql://")
        or fields.get("sslmode") != "verify-full"
        or not fields.get("host")
        or not fields.get("user")
        or fields["user"] == "forge_app"
    ):
        raise PermissionError("Dedicated TLS migration role required")
    with psycopg.connect(
        uri,
        connect_timeout=5,
        options="-c default_transaction_read_only=on -c statement_timeout=5000",
    ) as conn:
        if conn.execute("SELECT version_num FROM public.alembic_version LIMIT 2").fetchall() != [
            ("0033",)
        ]:
            raise RuntimeError("Apply approved expand migrations before deployment")
        if conn.execute("""
            SELECT count(*) FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
            WHERE c.relrowsecurity AND c.relforcerowsecurity AND (
              (n.nspname='public' AND c.relname IN ('runs','incidents','events')) OR
              (n.nspname='forge_checkpoint' AND c.relname IN ('checkpoints','checkpoint_blobs','checkpoint_writes')))
        """).fetchone() != (6,):
            raise RuntimeError("Missing tenant protections")
        if conn.execute(
            "SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname='forge_app'"
        ).fetchone() != (False, False):
            raise RuntimeError("Invalid runtime role")
        if conn.execute(
            "SELECT 1 FROM public.users WHERE issuer IN ('urn:agentforge:lab','http://127.0.0.1:18180/realms/forge') LIMIT 1"
        ).fetchone():
            raise PermissionError("Unexpected lab identities")
    print("External schema compatibility passed in read-only mode")
