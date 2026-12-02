"""Idempotent migration for databases created before multi-provider login.

``Base.metadata.create_all`` (see ``init_db``) creates any table that does
not exist yet, so the new ``user_identities`` table appears automatically on
both fresh and existing databases. It does **not** alter a table that
already exists, so two changes need explicit migration on a database that
predates this feature:

1. ``auth_sessions`` needs a ``provider`` column.
2. ``users.github_id`` needs its ``NOT NULL`` constraint dropped, so a user
   who signs in with Google, Microsoft, or Cognito first (and never links a
   GitHub account) can be stored.

This module is called once at startup, after ``init_db``. It is safe to run
on every boot: each step first checks whether it is already applied.
"""

from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger("autoheal.migrate")


def run_migrations(engine: Engine) -> None:
    dialect = engine.dialect.name
    with engine.begin() as conn:
        _ensure_auth_sessions_provider_column(conn, dialect)
        _ensure_users_github_id_nullable(conn, dialect)


def _ensure_auth_sessions_provider_column(conn, dialect: str) -> None:
    inspector = inspect(conn)
    if "auth_sessions" not in inspector.get_table_names():
        return  # fresh database; create_all will make it correctly
    columns = {c["name"] for c in inspector.get_columns("auth_sessions")}
    if "provider" in columns:
        return

    logger.info("Migration: adding auth_sessions.provider (defaulting existing rows to 'github')")
    conn.execute(
        text(
            "ALTER TABLE auth_sessions "
            "ADD COLUMN provider VARCHAR(32) NOT NULL DEFAULT 'github'"
        )
    )


def _ensure_users_github_id_nullable(conn, dialect: str) -> None:
    inspector = inspect(conn)
    if "users" not in inspector.get_table_names():
        return  # fresh database; create_all will make it correctly

    if dialect == "sqlite":
        _sqlite_make_github_id_nullable(conn)
    elif dialect == "postgresql":
        _postgres_make_github_id_nullable(conn)
    else:
        logger.warning(
            "Skipping users.github_id nullability migration for unsupported "
            "dialect %r. If this database predates multi-provider login, "
            "drop the NOT NULL constraint on users.github_id by hand.",
            dialect,
        )


def _postgres_make_github_id_nullable(conn) -> None:
    row = conn.execute(
        text(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_name = 'users' AND column_name = 'github_id'"
        )
    ).first()
    if row is None or row[0] == "YES":
        return
    logger.info("Migration: dropping NOT NULL on users.github_id")
    conn.execute(text("ALTER TABLE users ALTER COLUMN github_id DROP NOT NULL"))


def _sqlite_make_github_id_nullable(conn) -> None:
    """Rebuild the ``users`` table with ``github_id`` nullable.

    SQLite cannot alter a column's constraints in place, so this follows
    SQLite's documented 12-step ``ALTER TABLE`` procedure: create the new
    table, copy the data across, drop the old table, rename the new one into
    place. It runs inside the caller's transaction, so a failure rolls the
    whole thing back rather than leaving the database half-migrated.
    """
    row = conn.execute(text("PRAGMA table_info(users)")).mappings().all()
    github_id_column = next((c for c in row if c["name"] == "github_id"), None)
    if github_id_column is None or github_id_column["notnull"] == 0:
        return  # already nullable, or column missing entirely (fresh schema)

    logger.info("Migration: rebuilding users table so github_id is nullable")

    conn.execute(text("PRAGMA foreign_keys=OFF"))
    conn.execute(
        text(
            """
            CREATE TABLE users__migrating (
                id VARCHAR(32) NOT NULL PRIMARY KEY,
                github_id INTEGER,
                login VARCHAR(128) NOT NULL,
                name VARCHAR(256),
                email VARCHAR(256),
                avatar_url VARCHAR(512),
                is_admin BOOLEAN,
                created_at DATETIME,
                last_login_at DATETIME
            )
            """
        )
    )
    conn.execute(
        text(
            """
            INSERT INTO users__migrating
                (id, github_id, login, name, email, avatar_url, is_admin,
                 created_at, last_login_at)
            SELECT id, github_id, login, name, email, avatar_url, is_admin,
                   created_at, last_login_at
            FROM users
            """
        )
    )
    conn.execute(text("DROP TABLE users"))
    conn.execute(text("ALTER TABLE users__migrating RENAME TO users"))
    conn.execute(text("CREATE UNIQUE INDEX ix_users_github_id ON users (github_id)"))
    conn.execute(text("CREATE INDEX ix_users_login ON users (login)"))
    conn.execute(text("PRAGMA foreign_keys=ON"))
