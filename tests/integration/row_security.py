"""Run inside a disposable lab using the runtime role and a one-connection pool."""
import sys
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from packages.core.runtime import Settings

config = Settings()
if config.profile != "lab" or not config.database_url:
    raise RuntimeError("Disposable lab required")
a, b = (UUID(value) for value in sys.argv[1:3])
dsn = config.database_url.get_secret_value().replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(dsn, pool_size=1, max_overflow=0, hide_parameters=True)
scope = text("SELECT set_config('agentforge.tenant_id', :id, true)")
read = text("SELECT title FROM incidents WHERE incident_id='INC-001'")
with engine.begin() as conn:
    pid = conn.execute(text("SELECT pg_backend_pid()")).scalar_one()
    assert not conn.execute(read).all()
    conn.execute(scope, {"id": str(a)})
    assert conn.execute(text("SELECT tenant_id FROM retention_policies")).scalar_one() == a
    first = conn.execute(read).scalar_one()
    assert first != "Boreal only"
    assert not conn.execute(text("SELECT * FROM memberships WHERE tenant_id=:b"), {"b": b}).all()
    for statement in ("UPDATE incidents SET title='illegal' WHERE tenant_id=:b",
                      "DELETE FROM incidents WHERE tenant_id=:b"):
        assert conn.execute(text(statement), {"b": b}).rowcount == 0
    for statement in (
            "UPDATE incidents SET tenant_id=:b WHERE incident_id='INC-002'",
            """INSERT INTO incidents(tenant_id,incident_id,title,observed_at,seed,sources)
               VALUES (:b,'INC-010','illegal',now(),1,'[]')"""):
        try:
            with conn.begin_nested():
                conn.execute(text(statement), {"b": b})
        except ProgrammingError as error:
            assert getattr(error.orig, "sqlstate", None) == "42501"
        else:
            raise AssertionError("Cross-tenant write")
with engine.begin() as conn:
    assert conn.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid
    assert not conn.execute(read).all()
    conn.execute(scope, {"id": str(b)})
    assert conn.execute(read).scalar_one() == "Boreal only"
    assert not conn.execute(text("SELECT * FROM runs")).all()
    assert not conn.execute(text("SELECT * FROM mutations")).all()
    conn.execute(text("""
        INSERT INTO mutations(tenant_id,actor,operation,key_hash,body_hash)
        SELECT tenant_id,user_id,'run',encode(sha256(convert_to('abc','UTF8')),'hex'),'fixture'
        FROM memberships LIMIT 1
    """))
    assert conn.execute(text("SELECT count(*) FROM mutations")).scalar_one() == 1
    assert not conn.execute(text("SELECT * FROM events")).all()
with engine.begin() as conn:
    assert not conn.execute(read).all()
engine.dispose()
print("RLS isolation, reused connection, negative writes passed")
