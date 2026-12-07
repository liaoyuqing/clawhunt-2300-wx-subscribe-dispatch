"""Create the disposable database used by the integration tests.

Environment:
    TEST_ADMIN_URL  connection URL for an existing database on the server
                    (the maintenance database is enough)
    TEST_DB_NAME    database to create, default clawhunt2300
"""

from __future__ import annotations

import os
import re

import psycopg

NAME_PATTERN = re.compile(r"^[a-z0-9_]{1,63}$")


def main() -> None:
    admin_url = os.environ.get("TEST_ADMIN_URL")
    if not admin_url:
        raise SystemExit("TEST_ADMIN_URL is required")
    name = os.environ.get("TEST_DB_NAME", "clawhunt2300")
    if not NAME_PATTERN.match(name):
        raise SystemExit("TEST_DB_NAME may only contain lower case letters, digits and underscores")

    dsn = admin_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(dsn, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
        ).fetchone()
        if exists:
            print(f"database {name} already exists")
            return
        connection.execute(f'CREATE DATABASE "{name}"')
        print(f"database {name} created")


if __name__ == "__main__":
    main()
