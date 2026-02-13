from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .db import connect_db, ensure_raw_records_table
from .loader import LoadResult, OnConflictMode, load_records_csv


def _resolve_records_csv_path(
    source_id: str,
    batch_id: str,
    records_csv: str | None,
    out_dir: str,
) -> Path:
    if records_csv:
        return Path(records_csv)
    return Path(out_dir) / source_id / batch_id / "records.csv"


def run_load(
    source_id: str,
    batch_id: str,
    records_csv: str | None,
    out_dir: str,
    dsn: str | None,
    schema: str = "raw",
    table: str = "records",
    on_conflict: OnConflictMode = "ignore",
    chunksize: int = 2000,
) -> LoadResult:
    records_csv_path = _resolve_records_csv_path(
        source_id=source_id,
        batch_id=batch_id,
        records_csv=records_csv,
        out_dir=out_dir,
    )
    if not records_csv_path.exists():
        raise FileNotFoundError(f"records.csv not found: {records_csv_path}")

    with connect_db(dsn) as conn:
        with conn.transaction():
            ensure_raw_records_table(conn=conn, schema=schema, table=table)
            result = load_records_csv(
                conn=conn,
                records_csv_path=records_csv_path,
                batch_id=batch_id,
                source_id=source_id,
                schema=schema,
                table=table,
                on_conflict=on_conflict,
                chunksize=chunksize,
            )

    table_full_name = f"{schema}.{table}"
    print(
        "source_id={source_id} batch_id={batch_id} records_csv_path={path} "
        "inserted_count={inserted_count} conflict_count={conflict_count} table_full_name={table_full_name}".format(
            source_id=source_id,
            batch_id=batch_id,
            path=records_csv_path,
            inserted_count=result.inserted_count,
            conflict_count=result.conflict_count,
            table_full_name=table_full_name,
        )
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="W-LOAD-01 PostgreSQL raw loader")
    parser.add_argument("--dsn", default=None)
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--records-csv", default=None)
    parser.add_argument("--out-dir", default="out")
    parser.add_argument("--schema", default="raw")
    parser.add_argument("--table", default="records")
    parser.add_argument("--on-conflict", choices=("ignore", "error"), default="ignore")
    parser.add_argument("--chunksize", type=int, default=2000)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        run_load(
            source_id=args.source_id,
            batch_id=args.batch_id,
            records_csv=args.records_csv,
            out_dir=args.out_dir,
            dsn=args.dsn,
            schema=args.schema,
            table=args.table,
            on_conflict=args.on_conflict,
            chunksize=args.chunksize,
        )
    except Exception as exc:  # noqa: BLE001
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
