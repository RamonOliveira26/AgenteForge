"""Privileged entrypoint for a disposable lab database only."""
import os
import re

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

from packages.core.runtime import Settings
from packages.storage.lab import seed


def migrate() -> None:
    config = Settings()
    password = os.environ["AF_RUNTIME_PASSWORD"]
    if config.profile != "lab" or not config.database_url or not config.local_demo:
        raise RuntimeError("Local migration profile required")
    if not re.fullmatch("[a-f0-9]{64}", password):
        raise RuntimeError("Invalid application credentials")
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(config.database_url.get_secret_value()) as conn:
        conn.execute(sql.SQL("ALTER ROLE forge_app PASSWORD {}").format(sql.Literal(password)))
    org, version = seed(config)
    print(f"Aurora {org} workflow {version}")


if __name__ == "__main__":
    migrate()
