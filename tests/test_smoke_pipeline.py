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
    pytest.skip("DATABASE_URL is not set; skipping end-to-end pipeline smoke test.", allow_module_level=True)


def _write_sample_source_csv(path: Path) -> None:
    rows = [
        {"tx_date": "2026-01-05", "amount": "1000", "counterparty": "주식회사 샘플", "memo": "급여 지급"},
        {"tx_date": "2026-01-06", "amount": "2500", "counterparty": "주식회사 샘플", "memo": "임대 비용"},
        {"tx_date": "2026-01-07", "amount": "-300", "counterparty": "테스트상사", "memo": "세금 조정"},
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["tx_date", "amount", "counterparty", "memo"])
        writer.writeheader()
        writer.writerows(rows)


def test_smoke_pipeline_end_to_end(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    sample_file = source_dir / "sample_001.csv"
    _write_sample_source_csv(sample_file)

    batch_id = f"SMOKE_{uuid.uuid4().hex[:10]}"
    source_id = "T01_sample_csv"

    with connect_db(DATABASE_URL) as conn:
        with conn.transaction():
            execute_sql_files_sorted(conn, Path("db/ddl"))

    ingest_result = run_ingest_source(
        source_id=source_id,
        batch_id=batch_id,
        source_dir=str(source_dir),
        input_glob="sample_*.csv",
        archive_processed=False,
        config_dir="configs",
        dsn=DATABASE_URL,
    )
    assert ingest_result.row_count == 3

    raw_result = run_build_raw(
        source_id=source_id,
        batch_id=batch_id,
        config_dir="configs",
        dsn=DATABASE_URL,
    )
    assert raw_result.row_count == 3
    assert raw_result.parsing_failed_date_count == 0

    ssot_result = run_build_ssot(
        source_id=source_id,
        batch_id=batch_id,
        config_dir="configs",
        dsn=DATABASE_URL,
    )
    assert ssot_result.journal_count == 3
    assert ssot_result.journal_line_count == 6

    rpt_result = run_build_reports(
        batch_id=batch_id,
        config_dir="configs",
        dsn=DATABASE_URL,
    )
    assert rpt_result.daily_count > 0
    assert rpt_result.monthly_count > 0

    with connect_db(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM src.source_object WHERE batch_id = %s", (batch_id,))
            src_count = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM raw.raw_record WHERE batch_id = %s", (batch_id,))
            raw_count = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM ssot.journal WHERE batch_id = %s", (batch_id,))
            journal_count = int(cur.fetchone()[0])
            cur.execute(
                """
                SELECT count(*)
                FROM ssot.journal_line jl
                JOIN ssot.journal j ON j.id = jl.journal_id
                WHERE j.batch_id = %s
                """,
                (batch_id,),
            )
            journal_line_count = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM rpt.daily_report WHERE batch_id = %s", (batch_id,))
            daily_count = int(cur.fetchone()[0])

    assert src_count == 3
    assert raw_count == 3
    assert journal_count == 3
    assert journal_line_count == 6
    assert daily_count > 0
