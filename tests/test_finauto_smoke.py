from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from finauto.cli import main as finauto_main
from load.db import connect_db, ensure_raw_records_table

psycopg = pytest.importorskip("psycopg")
sql = psycopg.sql

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    pytest.skip("DATABASE_URL is not set; skipping finauto smoke test.", allow_module_level=True)


def test_normalize_ledger_creates_evidence(tmp_path: Path) -> None:
    source_table = f"records_norm_src_{uuid.uuid4().hex[:8]}"
    stage_table = f"ledger_norm_stg_{uuid.uuid4().hex[:8]}"
    source_id = "S09_TEST"

    with connect_db(DATABASE_URL) as conn:
        with conn.transaction():
            ensure_raw_records_table(conn=conn, schema="raw", table=source_table)
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL(
                        """
                        INSERT INTO raw.{} (
                            batch_id, source_id, source_file, sheet_name, row_number, parsing_failed_date, payload
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """
                    ).format(sql.Identifier(source_table)),
                    (
                        "batch_test",
                        source_id,
                        "file.xls",
                        "Sheet1",
                        1,
                        False,
                        psycopg.types.json.Jsonb({"거래처": "(주)모빌리티네트웍스", "적요": "관리비"}),
                    ),
                )

    project_config = tmp_path / "project.yaml"
    project_config.write_text(
        json.dumps(
            {
                "db": {"dsn_env": "DATABASE_URL"},
                "ledger": {
                    "source_schema": "raw",
                    "source_table": source_table,
                    "source_mode": "payload_jsonb",
                    "source_pk": "id",
                    "normalized_schema": "raw",
                    "normalized_table": stage_table,
                },
                "paths": {
                    "evidence_dir": str(tmp_path / "evidence"),
                    "report_dir": str(tmp_path / "reports"),
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    normalize_config = tmp_path / "ledger_normalize.yaml"
    normalize_config.write_text(
        json.dumps(
            {
                "targets": {
                    "ledger": {
                        "schema": "raw",
                        "table": source_table,
                        "source_id": source_id,
                        "source_mode": "payload_jsonb",
                        "id_column": "id",
                        "columns": {"party_name": "거래처", "memo": "적요"},
                    }
                },
                "canonicalization": {
                    "trim": True,
                    "collapse_spaces": True,
                    "remove_special_chars": False,
                },
                "synonyms": {
                    "거래처": [
                        {"from": "(주)모빌리티네트웍스", "to": "주식회사 모빌리티네트웍스"}
                    ],
                    "적요": [],
                },
                "regex_rules": [],
                "output_columns": {
                    "party_name_norm": "거래처_정규화",
                    "memo_norm": "적요_정규화",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    run_id = f"RUN-{uuid.uuid4().hex[:8]}"
    rc = finauto_main(
        [
            "normalize-ledger",
            "--approval-id",
            "DIR-NORM-TEST",
            "--run-id",
            run_id,
            "--config",
            str(project_config),
            "--normalize-config",
            str(normalize_config),
            "--dsn",
            DATABASE_URL,
        ]
    )
    assert rc == 0

    evidence_path = tmp_path / "evidence" / f"{run_id}.json"
    assert evidence_path.exists()
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert evidence["status"] == "OK"
    assert evidence["command"] == "normalize-ledger"

    with connect_db(DATABASE_URL) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("DROP TABLE IF EXISTS raw.{}")
                    .format(sql.Identifier(stage_table))
                )
                cur.execute(
                    sql.SQL("DROP TABLE IF EXISTS raw.{}")
                    .format(sql.Identifier(source_table))
                )


def test_validate_creates_five_evidence_files(tmp_path: Path) -> None:
    source_table = f"records_validate_src_{uuid.uuid4().hex[:8]}"
    source_id = "S09_VALIDATE_TEST"
    run_id = f"RUN-{uuid.uuid4().hex[:8]}"

    with connect_db(DATABASE_URL) as conn:
        with conn.transaction():
            ensure_raw_records_table(conn=conn, schema="raw", table=source_table)
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL(
                        """
                        INSERT INTO raw.{} (
                            batch_id, source_id, source_file, sheet_name, row_number, parsing_failed_date, payload
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """
                    ).format(sql.Identifier(source_table)),
                    (
                        "batch_test",
                        source_id,
                        "file.xls",
                        "Sheet1",
                        1,
                        False,
                        psycopg.types.json.Jsonb({"거래처": "테스트", "적요": "관리비", "지급(원)": "1000"}),
                    ),
                )

    project_config = tmp_path / "project.yaml"
    project_config.write_text(
        json.dumps(
            {
                "db": {"dsn_env": "DATABASE_URL"},
                "ledger": {
                    "source_schema": "raw",
                    "source_table": source_table,
                    "source_id": source_id,
                },
                "paths": {
                    "evidence_dir": str(tmp_path / "evidence"),
                    "report_dir": str(tmp_path / "reports"),
                },
                "business_semantics": {
                    "scope": {"dataset": ["raw_records"]},
                    "required_identifiers": [
                        "batch_id",
                        "source_id",
                        "source_file",
                        "sheet_name",
                        "row_number",
                    ],
                    "duplicate_policy": ["forbid"],
                    "date_policy": ["use_parsing_failed_date_flag"],
                    "amount_policy": ["strict_numeric_when_present"],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    rc = finauto_main(
        [
            "validate",
            "--approval-id",
            "DIR-VAL-TEST",
            "--run-id",
            run_id,
            "--config",
            str(project_config),
            "--dsn",
            DATABASE_URL,
        ]
    )
    assert rc == 0

    evidence_run_dir = tmp_path / "evidence" / run_id
    assert (evidence_run_dir / "null_counts.csv").exists()
    assert (evidence_run_dir / "duplicate_counts.csv").exists()
    assert (evidence_run_dir / "date_parse_failures.csv").exists()
    assert (evidence_run_dir / "amount_parse_failures.csv").exists()
    assert (evidence_run_dir / "validation_log.csv").exists()

    with connect_db(DATABASE_URL) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("DROP TABLE IF EXISTS raw.{}")
                    .format(sql.Identifier(source_table))
                )
                cur.execute("DELETE FROM marts.validation_log WHERE run_id = %s", (run_id,))
