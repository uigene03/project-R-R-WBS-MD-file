from __future__ import annotations

import csv
import os
import uuid
from pathlib import Path

import pytest

from extract.contract import META_FIELDS

psycopg = pytest.importorskip("psycopg")
sql = psycopg.sql
from load.db import connect_db, ensure_raw_records_table
from load.loader import load_records_csv


DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    pytest.skip("DATABASE_URL is not set; skipping PostgreSQL loader smoke test.", allow_module_level=True)


def _write_sample_records_csv(path: Path, source_id: str) -> None:
    fieldnames = list(META_FIELDS) + ["대표자명", "주소"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for i in range(10):
            writer.writerow(
                {
                    "parsing_failed_date": False,
                    "source_id": source_id,
                    "source_file": "sample.xlsx",
                    "sheet_name": "Sheet1",
                    "row_number": i + 1,
                    "대표자명": f"대표자{i}",
                    "주소": f"서울시 {i}",
                }
            )


def test_load_smoke_postgres(tmp_path: Path) -> None:
    source_id = "S07_우리은행_거래내역조회_xlsx"
    batch_id = "20260211_test_load"
    schema = "raw"
    table = f"records_test_{uuid.uuid4().hex[:8]}"
    records_csv_path = tmp_path / "records.csv"
    _write_sample_records_csv(records_csv_path, source_id=source_id)

    with connect_db(DATABASE_URL) as conn:
        with conn.transaction():
            ensure_raw_records_table(conn=conn, schema=schema, table=table)
            first = load_records_csv(
                conn=conn,
                records_csv_path=records_csv_path,
                batch_id=batch_id,
                source_id=source_id,
                schema=schema,
                table=table,
                on_conflict="ignore",
                chunksize=4,
            )

        with conn.transaction():
            second = load_records_csv(
                conn=conn,
                records_csv_path=records_csv_path,
                batch_id=batch_id,
                source_id=source_id,
                schema=schema,
                table=table,
                on_conflict="ignore",
                chunksize=4,
            )

        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("SELECT count(*) FROM {}.{} WHERE batch_id = %s AND source_id = %s").format(
                    sql.Identifier(schema),
                    sql.Identifier(table),
                ),
                (batch_id, source_id),
            )
            loaded_count = cur.fetchone()[0]

        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("DROP TABLE IF EXISTS {}.{}").format(
                        sql.Identifier(schema),
                        sql.Identifier(table),
                    )
                )

    assert first.input_count == 10
    assert first.inserted_count == 10
    assert first.conflict_count == 0
    assert second.input_count == 10
    assert second.inserted_count == 0
    assert second.conflict_count == 10
    assert loaded_count == 10
