from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"


def is_postgres_url(database_url: str | None) -> bool:
    return bool(database_url and database_url.strip().startswith(("postgres://", "postgresql://")))


def _strip_sqlite_pragmas(sql: str) -> str:
    lines = [
        line for line in sql.splitlines()
        if not line.strip().upper().startswith("PRAGMA ")
    ]
    return "\n".join(lines)


def connect(database_path: str | Path, database_url: str = "") -> Any:
    if is_postgres_url(database_url):
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(database_url.strip(), row_factory=dict_row, autocommit=True)

    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def init_db(database_path: str | Path, database_url: str = "") -> None:
    """Crea el esquema si no existe. Idempotente (CREATE ... IF NOT EXISTS)."""
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = connect(database_path, database_url=database_url)
    try:
        if is_postgres_url(database_url):
            conn.execute(_strip_sqlite_pragmas(sql))
        else:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(sql)
            conn.execute("PRAGMA foreign_keys = ON")
    finally:
        conn.close()


@contextmanager
def get_conn(database_path: str | Path, database_url: str = "") -> Iterator[Any]:
    conn = connect(database_path, database_url=database_url)
    try:
        yield conn
    finally:
        conn.close()
