"""Connection + tiny SQL-file migration runner."""
from __future__ import annotations

import os
import re
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def database_url() -> str:
    return os.environ.get("GENESIS_DATABASE_URL", "dbname=genesis_engine")


# The long-lived local database. Tests and destructive CLI commands (eval, migrate --down)
# refuse it unless CI=true or GENESIS_ALLOW_SHARED_DB=1; use scripts/wt-db.sh instead.
SHARED_DB = "genesis_engine"


def targets_shared_db(url: str | None = None, *, allow_override: bool = True) -> bool:
    """True when the connection would land in the shared database and that is not allowed."""
    dbname = conninfo_to_dict(url or database_url()).get("dbname")
    if not allow_override:
        # Require an explicit database so libpq cannot fall back to the shared one.
        return not dbname or dbname == SHARED_DB
    allowed = os.environ.get("CI") == "true" or os.environ.get("GENESIS_ALLOW_SHARED_DB") == "1"
    return dbname == SHARED_DB and not allowed


def schema_name() -> str:
    schema = os.environ.get("GENESIS_SCHEMA", "genesis")
    if not _SCHEMA_RE.match(schema):
        raise ValueError(f"invalid schema name: {schema!r}")
    return schema


def connect(schema: str | None = None, url: str | None = None, *, fresh_schema: bool = False) -> psycopg.Connection:
    """Set the search path to `<schema>, public`. A fresh schema must not exist yet."""
    schema = schema or schema_name()
    if not _SCHEMA_RE.match(schema):
        raise ValueError(f"invalid schema name: {schema!r}")
    conn = psycopg.connect(url or database_url(), row_factory=dict_row, autocommit=False)
    create = "CREATE SCHEMA {}" if fresh_schema else "CREATE SCHEMA IF NOT EXISTS {}"
    try:
        conn.execute(sql.SQL(create).format(sql.Identifier(schema)))
        conn.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
        conn.commit()
    except Exception:
        conn.close()
        raise
    return conn


def truncate_all(conn: psycopg.Connection) -> None:
    """Empty every table of the connection's current schema (tests / eval resets only)."""
    tables = [r["table_name"] for r in conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()"
        " AND table_type = 'BASE TABLE' AND table_name <> 'schema_migrations'")]
    if tables:
        conn.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(
            sql.SQL(", ").join(sql.Identifier(t) for t in tables)))
    conn.commit()


def _migration_files(direction: str) -> list[tuple[str, Path]]:
    files = sorted(MIGRATIONS_DIR.glob(f"*.{direction}.sql"))
    return [(f.name.split(".")[0], f) for f in files]


def migrate(conn: psycopg.Connection, direction: str = "up") -> list[str]:
    """Apply pending `up` migrations, or roll back all applied ones with `down`."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    applied = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}
    done: list[str] = []
    if direction == "up":
        for version, path in _migration_files("up"):
            if version in applied:
                continue
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
            done.append(version)
    elif direction == "down":
        for version, path in reversed(_migration_files("down")):
            if version not in applied:
                continue
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("DELETE FROM schema_migrations WHERE version = %s", (version,))
            done.append(version)
    else:
        raise ValueError("direction must be 'up' or 'down'")
    conn.commit()
    return done
