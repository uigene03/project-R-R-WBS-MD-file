from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import psycopg


def resolve_dsn(dsn: str | None = None) -> str:
    resolved = dsn or os.getenv("FINANCE_AUTO_DSN") or os.getenv("DATABASE_URL")
    if not resolved:
        raise ValueError("PostgreSQL DSN is required. Use --dsn or set FINANCE_AUTO_DSN / DATABASE_URL.")
    return resolved


def connect_db(dsn: str | None = None) -> psycopg.Connection:
    return psycopg.connect(resolve_dsn(dsn))


def execute_sql_file(conn: psycopg.Connection, path: str | Path) -> None:
    sql_path = Path(path)
    if not sql_path.exists():
        raise FileNotFoundError(f"SQL file not found: {sql_path}")
    script = sql_path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(script)


def execute_sql_files_sorted(conn: psycopg.Connection, directory: str | Path, pattern: str = "*.sql") -> None:
    sql_dir = Path(directory)
    for path in sorted(sql_dir.glob(pattern)):
        execute_sql_file(conn=conn, path=path)


def fetch_all_dict(conn: psycopg.Connection, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(query, params)
        columns = [col.name for col in cur.description or []]
        rows = cur.fetchall()
    return [dict(zip(columns, row, strict=False)) for row in rows]
