from __future__ import annotations

import os

import psycopg
from psycopg import sql
from psycopg.errors import DuplicateObject


def resolve_dsn(dsn: str | None) -> str:
    resolved = dsn or os.getenv("DATABASE_URL")
    if not resolved:
        raise ValueError("PostgreSQL DSN is required. Use --dsn or set DATABASE_URL.")
    return resolved


def connect_db(dsn: str | None) -> psycopg.Connection:
    return psycopg.connect(resolve_dsn(dsn))


def table_exists(conn: psycopg.Connection, schema: str, table: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = %s
              AND table_name = %s
            LIMIT 1
            """,
            (schema, table),
        )
        return cur.fetchone() is not None


def _constraint_name(table: str) -> str:
    return f"{table}_batch_source_file_sheet_row_key"[:63]


def ensure_raw_records_table(conn: psycopg.Connection, schema: str, table: str) -> None:
    with conn.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        cur.execute(
            sql.SQL(
                """
                CREATE TABLE IF NOT EXISTS {}.{} (
                    id bigserial PRIMARY KEY,
                    batch_id text NOT NULL,
                    source_id text NOT NULL,
                    source_file text NOT NULL,
                    sheet_name text NOT NULL,
                    row_number integer NOT NULL,
                    parsing_failed_date boolean NOT NULL,
                    payload jsonb NOT NULL,
                    ingested_at timestamptz NOT NULL DEFAULT now()
                )
                """
            ).format(sql.Identifier(schema), sql.Identifier(table))
        )

        constraint_name = _constraint_name(table)
        cur.execute(
            """
            SELECT 1
            FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            WHERE n.nspname = %s
              AND t.relname = %s
              AND c.conname = %s
            LIMIT 1
            """,
            (schema, table, constraint_name),
        )
        if cur.fetchone() is None:
            try:
                cur.execute(
                    sql.SQL(
                        """
                        ALTER TABLE {}.{}
                        ADD CONSTRAINT {} UNIQUE (
                            batch_id, source_id, source_file, sheet_name, row_number
                        )
                        """
                    ).format(
                        sql.Identifier(schema),
                        sql.Identifier(table),
                        sql.Identifier(constraint_name),
                    )
                )
            except DuplicateObject:
                pass

