from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from packages.core.runtime import Settings

config = Settings()
if config.profile != "lab" or not config.database_url:
    raise RuntimeError("Local migrations require lab profile")

dsn = config.database_url.get_secret_value().replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(dsn, poolclass=NullPool, hide_parameters=True)
with engine.connect() as connection, connection.begin():
    connection.exec_driver_sql("SET LOCAL lock_timeout = '30s'")
    connection.exec_driver_sql("SELECT pg_advisory_xact_lock(762418,2)")
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
