from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from psycopg.types.json import Jsonb

from core.config import load_runtime_config
from core.db import connect_db, execute_sql_file
from core.hashing import file_sha256, row_hash
from core.io import archive_file, discover_files, file_meta
from core.logger import get_logger


@dataclass(frozen=True)
class IngestResult:
    source_id: str
    batch_id: str
    file_count: int
    row_count: int


def _col_to_index(col: str) -> int:
    value = 0
    for ch in col.upper():
        if not ("A" <= ch <= "Z"):
            raise ValueError(f"Invalid column letter: {col}")
        value = (value * 26) + (ord(ch) - ord("A") + 1)
    return value - 1


def _value_or_none(value: Any) -> Any:
    if pd.isna(value):
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped != "" else None
    return value


def _dedupe_headers(headers: Iterable[str]) -> list[str]:
    counts: dict[str, int] = {}
    out: list[str] = []
    for raw in headers:
        key = raw or ""
        counts[key] = counts.get(key, 0) + 1
        if counts[key] == 1:
            out.append(key)
        else:
            out.append(f"{key}__{counts[key]}")
    return out


def _excel_records(path: Path, rule: dict[str, Any]) -> list[tuple[str, int, dict[str, Any]]]:
    sheet_names_cfg = rule.get("sheet_names")
    header_row = int(rule.get("header_row", 1))
    start_col = str(rule.get("start_col", "A"))
    end_col = str(rule.get("end_col", "Z"))
    start_col_idx = _col_to_index(start_col)
    end_col_idx = _col_to_index(end_col)

    all_records: list[tuple[str, int, dict[str, Any]]] = []
    with pd.ExcelFile(path) as excel_file:
        workbook_sheets = list(excel_file.sheet_names)
        if isinstance(sheet_names_cfg, list) and sheet_names_cfg:
            target_sheets = [name for name in sheet_names_cfg if name in workbook_sheets]
        else:
            target_sheets = workbook_sheets

        for sheet_name in target_sheets:
            df = pd.read_excel(path, sheet_name=sheet_name, header=None, dtype=object)
            if df.empty:
                continue
            header_idx = header_row - 1
            if header_idx >= len(df):
                continue

            raw_headers = [
                "" if pd.isna(v) else str(v)
                for v in df.iloc[header_idx, start_col_idx : end_col_idx + 1].tolist()
            ]
            headers = _dedupe_headers(raw_headers)

            for row_idx in range(header_idx + 1, len(df)):
                values = [
                    _value_or_none(v)
                    for v in df.iloc[row_idx, start_col_idx : end_col_idx + 1].tolist()
                ]
                if all(v is None for v in values):
                    continue

                payload = {header: value for header, value in zip(headers, values, strict=False)}
                payload["original_headers"] = raw_headers
                all_records.append((sheet_name, row_idx + 1, payload))

    return all_records


def _csv_records(path: Path) -> list[tuple[str, int, dict[str, Any]]]:
    df = pd.read_csv(path, dtype=object)
    if df.empty:
        return []

    records: list[tuple[str, int, dict[str, Any]]] = []
    for idx, row in df.iterrows():
        payload = {
            str(col): _value_or_none(value)
            for col, value in row.to_dict().items()
        }
        records.append(("csv", int(idx) + 2, payload))
    return records


def _read_records(path: Path, rule: dict[str, Any]) -> list[tuple[str, int, dict[str, Any]]]:
    file_type = str(rule.get("file_type", path.suffix.lower().lstrip("."))).lower()
    if file_type in {"xlsx", "xls"}:
        return _excel_records(path, rule)
    if file_type == "csv":
        return _csv_records(path)
    raise ValueError(f"Unsupported file_type={file_type} for {path}")


def run_ingest_source(
    *,
    source_id: str,
    batch_id: str,
    source_dir: str = "data/source",
    archive_dir: str = "data/archive",
    input_glob: str | None = None,
    archive_processed: bool = False,
    config_dir: str = "configs",
    env_path: str | None = None,
    dsn: str | None = None,
) -> IngestResult:
    cfg = load_runtime_config(config_dir=config_dir, env_path=env_path)
    rule = cfg.source_rule(source_id)
    file_pattern = input_glob or str(rule.get("file_glob", "*"))
    files = discover_files(source_dir=source_dir, pattern=file_pattern)
    if not files:
        raise FileNotFoundError(f"No source files found. source_dir={source_dir} pattern={file_pattern}")

    logger = get_logger(__name__, batch_id=batch_id)
    logger.info("ingest_start source_id=%s file_count=%s", source_id, len(files))

    ddl_dir = cfg.project_root / "db" / "ddl"
    row_count = 0

    with connect_db(dsn) as conn:
        with conn.transaction():
            execute_sql_file(conn, ddl_dir / "00_schema.sql")
            execute_sql_file(conn, ddl_dir / "10_src.sql")

            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO src.ingestion_batch (batch_id, source_id, status, details)
                    VALUES (%s, %s, 'RUNNING', '{}'::jsonb)
                    ON CONFLICT (batch_id)
                    DO UPDATE SET source_id = EXCLUDED.source_id, status = 'RUNNING', started_at = now()
                    """,
                    (batch_id, source_id),
                )
                cur.execute(
                    "DELETE FROM src.source_object WHERE batch_id = %s AND source_id = %s",
                    (batch_id, source_id),
                )

            details: dict[str, Any] = {"files": []}
            for source_file in files:
                file_logger = get_logger(__name__, batch_id=batch_id, source_file=source_file.name)
                records = _read_records(path=source_file, rule=rule)
                file_logger.info("rows_detected=%s", len(records))

                rows: list[tuple[Any, ...]] = []
                for sheet_name, row_number, payload in records:
                    rows.append(
                        (
                            batch_id,
                            source_id,
                            str(source_file),
                            sheet_name,
                            row_number,
                            row_hash(payload),
                            Jsonb(payload),
                        )
                    )

                if rows:
                    with conn.cursor() as cur:
                        cur.executemany(
                            """
                            INSERT INTO src.source_object (
                                batch_id, source_id, source_file, sheet_name, row_number, row_hash, raw_record
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (batch_id, source_id, source_file, sheet_name, row_number)
                            DO UPDATE SET
                                row_hash = EXCLUDED.row_hash,
                                raw_record = EXCLUDED.raw_record,
                                ingested_at = now()
                            """,
                            rows,
                        )

                row_count += len(rows)
                file_info = file_meta(source_file)
                file_info["sha256"] = file_sha256(source_file)
                file_info["row_count"] = len(rows)
                details["files"].append(file_info)

            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE src.ingestion_batch
                    SET status = 'COMPLETED',
                        file_count = %s,
                        row_count = %s,
                        finished_at = now(),
                        details = %s
                    WHERE batch_id = %s
                    """,
                    (len(files), row_count, Jsonb(details), batch_id),
                )

    if archive_processed:
        for source_file in files:
            archive_file(path=source_file, archive_dir=archive_dir, batch_id=batch_id)

    logger.info("ingest_done source_id=%s file_count=%s row_count=%s", source_id, len(files), row_count)
    return IngestResult(source_id=source_id, batch_id=batch_id, file_count=len(files), row_count=row_count)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ingest source files into src schema")
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--source-dir", default="data/source")
    parser.add_argument("--archive-dir", default="data/archive")
    parser.add_argument("--input-glob", default=None)
    parser.add_argument("--archive", action="store_true", default=False)
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--env-path", default=None)
    parser.add_argument("--dsn", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_ingest_source(
        source_id=args.source_id,
        batch_id=args.batch_id,
        source_dir=args.source_dir,
        archive_dir=args.archive_dir,
        input_glob=args.input_glob,
        archive_processed=args.archive,
        config_dir=args.config_dir,
        env_path=args.env_path,
        dsn=args.dsn,
    )
    print(
        f"pipeline=ingest source_id={result.source_id} batch_id={result.batch_id} "
        f"file_count={result.file_count} row_count={result.row_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
