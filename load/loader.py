from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Literal

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from extract.contract import META_FIELDS

OnConflictMode = Literal["ignore", "error"]


@dataclass(frozen=True)
class LoadResult:
    input_count: int
    inserted_count: int
    conflict_count: int


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "t", "1", "yes", "y"}:
        return True
    if text in {"false", "f", "0", "no", "n"}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def _chunked(rows: Iterator[tuple], chunksize: int) -> Iterator[list[tuple]]:
    chunk: list[tuple] = []
    for row in rows:
        chunk.append(row)
        if len(chunk) >= chunksize:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _iter_insert_rows(
    records_csv_path: Path,
    batch_id: str,
    source_id: str,
) -> Iterator[tuple]:
    with records_csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        missing = [name for name in META_FIELDS if name not in fieldnames]
        if missing:
            raise ValueError(f"records.csv is missing meta fields: {missing}")

        meta_names = set(META_FIELDS)
        for idx, row in enumerate(reader, start=2):
            row_source_id = str(row["source_id"])
            if row_source_id != source_id:
                raise ValueError(
                    f"source_id mismatch at CSV row {idx}: expected={source_id!r}, actual={row_source_id!r}"
                )
            payload = {key: value for key, value in row.items() if key not in meta_names}
            yield (
                batch_id,
                row_source_id,
                str(row["source_file"]),
                str(row["sheet_name"]),
                int(str(row["row_number"])),
                _parse_bool(row["parsing_failed_date"]),
                Jsonb(payload),
            )


def _build_insert_sql(schema: str, table: str, batch_size: int, on_conflict: OnConflictMode) -> sql.Composed:
    single_row_placeholder = "(" + ", ".join(["%s"] * 7) + ")"
    values = ", ".join([single_row_placeholder] * batch_size)
    query = sql.SQL(
        """
        INSERT INTO {}.{} (
            batch_id, source_id, source_file, sheet_name, row_number, parsing_failed_date, payload
        )
        VALUES
        """
    ).format(sql.Identifier(schema), sql.Identifier(table)) + sql.SQL(values)
    if on_conflict == "ignore":
        query += sql.SQL(
            " ON CONFLICT (batch_id, source_id, source_file, sheet_name, row_number) DO NOTHING"
        )
    return query


def load_records_csv(
    conn: psycopg.Connection,
    records_csv_path: Path,
    batch_id: str,
    source_id: str,
    schema: str = "raw",
    table: str = "records",
    on_conflict: OnConflictMode = "ignore",
    chunksize: int = 2000,
) -> LoadResult:
    if chunksize <= 0:
        raise ValueError("chunksize must be > 0")
    if on_conflict not in {"ignore", "error"}:
        raise ValueError(f"Unsupported on_conflict mode: {on_conflict}")

    input_count = 0
    inserted_count = 0
    conflict_count = 0

    rows = _iter_insert_rows(records_csv_path=records_csv_path, batch_id=batch_id, source_id=source_id)
    with conn.cursor() as cur:
        for chunk in _chunked(rows, chunksize=chunksize):
            input_count += len(chunk)
            query = _build_insert_sql(schema=schema, table=table, batch_size=len(chunk), on_conflict=on_conflict)
            params: list[object] = [value for row in chunk for value in row]
            cur.execute(query, params)
            inserted_this_chunk = cur.rowcount if cur.rowcount != -1 else 0
            inserted_count += inserted_this_chunk
            if on_conflict == "ignore":
                conflict_count += len(chunk) - inserted_this_chunk

    return LoadResult(
        input_count=input_count,
        inserted_count=inserted_count,
        conflict_count=conflict_count,
    )
