from __future__ import annotations

import csv
import os
import uuid
from pathlib import Path

import pytest

from core.db import connect_db, execute_sql_files_sorted
from pipelines.build_raw import run_build_raw
from pipelines.build_reports import run_build_reports
from pipelines.build_ssot import run_build_ssot
from pipelines.ingest_source import run_ingest_source


DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    pytest.skip("DATABASE_URL is not set; skipping SQL checks test.", allow_module_level=True)


def _write_sample_source_csv(path: Path) -> None:
    rows = [
        {"tx_date": "2026-02-01", "amount": "1200", "counterparty": "주식회사 매핑", "memo": "급여 반영"},
        {"tx_date": "2026-02-02", "amount": "1500", "counterparty": "주식회사 매핑", "memo": "임대 정산"},
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["tx_date", "amount", "counterparty", "memo"])
        writer.writeheader()
        writer.writerows(rows)


def _run_minimal_pipeline(batch_id: str, source_dir: Path) -> None:
    source_id = "T01_sample_csv"
    run_ingest_source(
        source_id=source_id,
        batch_id=batch_id,
        source_dir=str(source_dir),
        input_glob="sample_*.csv",
        archive_processed=False,
        config_dir="configs",
        dsn=DATABASE_URL,
    )
    run_build_raw(source_id=source_id, batch_id=batch_id, config_dir="configs", dsn=DATABASE_URL)
    run_build_ssot(source_id=source_id, batch_id=batch_id, config_dir="configs", dsn=DATABASE_URL)
    run_build_reports(batch_id=batch_id, config_dir="configs", dsn=DATABASE_URL)


def test_checks_sql_all_pass(tmp_path: Path) -> None:
    batch_id = f"CHECK_{uuid.uuid4().hex[:10]}"
    source_dir = tmp_path / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    _write_sample_source_csv(source_dir / "sample_checks.csv")

    with connect_db(DATABASE_URL) as conn:
        with conn.transaction():
            execute_sql_files_sorted(conn, Path("db/ddl"))

    _run_minimal_pipeline(batch_id=batch_id, source_dir=source_dir)

    check_paths = sorted(Path("db/checks").glob("*.sql"))
    assert len(check_paths) == 4

    with connect_db(DATABASE_URL) as conn:
        for check_path in check_paths:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL finance_auto.batch_id = %s", (batch_id,))
                    cur.execute(check_path.read_text(encoding="utf-8"))
                    columns = [col.name for col in cur.description or []]
                    rows = cur.fetchall()

                assert rows, f"No result rows from check: {check_path}"
                assert "pass" in columns, f"check result must include pass column: {check_path}"

                pass_idx = columns.index("pass")
                failed_rows = [row for row in rows if bool(row[pass_idx]) is False]
                assert not failed_rows, f"Check failed: {check_path} rows={rows}"
