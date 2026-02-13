from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql



def resolve_dsn(dsn: str | None, dsn_env: str = "DATABASE_URL") -> str:
    resolved = dsn or os.getenv(dsn_env)
    if not resolved:
        raise ValueError(f"PostgreSQL DSN is required. Use --dsn or set {dsn_env}.")
    return resolved



def connect_db(dsn: str | None = None, dsn_env: str = "DATABASE_URL") -> psycopg.Connection:
    return psycopg.connect(resolve_dsn(dsn=dsn, dsn_env=dsn_env))



def ensure_ledger_stage_table(conn: psycopg.Connection, schema: str, table: str) -> None:
    with conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        cur.execute(
            sql.SQL(
                """
                CREATE TABLE IF NOT EXISTS {}.{} (
                    id bigserial PRIMARY KEY,
                    approval_id text NOT NULL,
                    run_id text NOT NULL,
                    source_schema text NOT NULL,
                    source_table text NOT NULL,
                    source_pk text NOT NULL,
                    party_name_raw text,
                    memo_raw text,
                    party_name_norm text,
                    memo_norm text,
                    normalized_values jsonb NOT NULL,
                    applied_rules jsonb NOT NULL,
                    created_at timestamptz NOT NULL DEFAULT now(),
                    UNIQUE (run_id, source_schema, source_table, source_pk)
                )
                """
            ).format(sql.Identifier(schema), sql.Identifier(table))
        )



def execute_sql_file(conn: psycopg.Connection, sql_file_path: str | Path) -> None:
    path = Path(sql_file_path)
    if not path.exists():
        raise FileNotFoundError(f"SQL file not found: {path}")
    script = path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(script)



def fetch_one_value(conn: psycopg.Connection, query: str, params: tuple[Any, ...]) -> Any:
    with conn.cursor() as cur:
        cur.execute(query, params)
        row = cur.fetchone()
        return row[0] if row else None


def ensure_validation_log_table(conn: psycopg.Connection, schema: str = "marts", table: str = "validation_log") -> None:
    with conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        cur.execute(
            sql.SQL(
                """
                CREATE TABLE IF NOT EXISTS {}.{} (
                    id bigserial PRIMARY KEY,
                    run_id text NOT NULL,
                    check_id text NOT NULL,
                    pass boolean NOT NULL,
                    fail_count integer NOT NULL,
                    evidence_ref text NOT NULL,
                    created_at timestamptz NOT NULL DEFAULT now()
                )
                """
            ).format(sql.Identifier(schema), sql.Identifier(table))
        )
