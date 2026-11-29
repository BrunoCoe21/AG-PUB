from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"


def connect(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def init_db(database_path: str | Path) -> None:
    """Crea el esquema si no existe. Idempotente (CREATE ... IF NOT EXISTS)."""
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = connect(database_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(sql)
        conn.execute("PRAGMA foreign_keys = ON")
    finally:
        conn.close()


@contextmanager
def get_conn(database_path: str | Path) -> Iterator[sqlite3.Connection]:
    conn = connect(database_path)
    try:
        yield conn
    finally:
        conn.close()
