from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd
from psycopg.types.json import Jsonb

from core.config import load_runtime_config
from core.db import connect_db, execute_sql_file
from core.logger import get_logger


@dataclass(frozen=True)
class RawBuildResult:
    source_id: str
    batch_id: str
    row_count: int
    parsing_failed_date_count: int
    parsing_failed_amount_count: int


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return pd.isna(value)


def _first_present(payload: dict[str, Any], candidates: list[str]) -> tuple[str | None, Any]:
    for key in candidates:
        if key not in payload:
            continue
        value = payload.get(key)
        if _is_blank(value):
            continue
        return key, value
    return None, None


def _parse_date(value: Any) -> tuple[date | None, bool]:
    if _is_blank(value):
        return None, False
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return None, True
    return ts.date(), False


def _parse_amount(value: Any) -> tuple[Decimal | None, bool]:
    if _is_blank(value):
        return None, False
    raw = str(value).replace(",", "").replace("원", "").strip()
    try:
        return Decimal(raw), False
    except InvalidOperation:
        return None, True


def run_build_raw(
    *,
    source_id: str,
    batch_id: str,
    config_dir: str = "configs",
    env_path: str | None = None,
    dsn: str | None = None,
) -> RawBuildResult:
    cfg = load_runtime_config(config_dir=config_dir, env_path=env_path)
    source_rule = cfg.source_rule(source_id)
    parse_candidates = source_rule.get("parse_candidates") or {}

    date_candidates = list(parse_candidates.get("date") or [])
    amount_candidates = list(parse_candidates.get("amount") or [])
    counterparty_candidates = list(parse_candidates.get("counterparty") or [])
    account_candidates = list(parse_candidates.get("account") or [])
    memo_candidates = list(parse_candidates.get("memo") or [])

    logger = get_logger(__name__, batch_id=batch_id)
    ddl_dir = cfg.project_root / "db" / "ddl"

    row_count = 0
    parsing_failed_date_count = 0
    parsing_failed_amount_count = 0

    with connect_db(dsn) as conn:
        with conn.transaction():
            execute_sql_file(conn, ddl_dir / "00_schema.sql")
            execute_sql_file(conn, ddl_dir / "10_src.sql")
            execute_sql_file(conn, ddl_dir / "20_raw.sql")

            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM raw.raw_record WHERE batch_id = %s AND source_id = %s",
                    (batch_id, source_id),
                )
                cur.execute(
                    """
                    SELECT id, source_file, sheet_name, row_number, raw_record
                    FROM src.source_object
                    WHERE batch_id = %s AND source_id = %s
                    ORDER BY id
                    """,
                    (batch_id, source_id),
                )
                source_rows = cur.fetchall()

            for src_id, source_file, sheet_name, row_number, payload in source_rows:
                payload_dict: dict[str, Any] = dict(payload)

                date_key, date_raw = _first_present(payload_dict, date_candidates)
                amount_key, amount_raw = _first_present(payload_dict, amount_candidates)
                counterparty_key, counterparty_val = _first_present(payload_dict, counterparty_candidates)
                account_key, account_val = _first_present(payload_dict, account_candidates)
                memo_key, memo_val = _first_present(payload_dict, memo_candidates)

                tx_date, failed_date = _parse_date(date_raw)
                amount, failed_amount = _parse_amount(amount_raw)

                if failed_date:
                    parsing_failed_date_count += 1
                if failed_amount:
                    parsing_failed_amount_count += 1

                used_keys = {
                    key
                    for key in (
                        date_key,
                        amount_key,
                        counterparty_key,
                        account_key,
                        memo_key,
                    )
                    if key is not None
                }
                raw_extra = {k: v for k, v in payload_dict.items() if k not in used_keys}

                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO raw.raw_record (
                            batch_id,
                            source_id,
                            source_object_id,
                            source_file,
                            sheet_name,
                            row_number,
                            tx_date,
                            parsing_failed_date,
                            amount,
                            parsing_failed_amount,
                            counterparty,
                            account_hint,
                            memo,
                            raw_extra
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                        )
                        ON CONFLICT (batch_id, source_id, source_file, sheet_name, row_number)
                        DO UPDATE SET
                            source_object_id = EXCLUDED.source_object_id,
                            tx_date = EXCLUDED.tx_date,
                            parsing_failed_date = EXCLUDED.parsing_failed_date,
                            amount = EXCLUDED.amount,
                            parsing_failed_amount = EXCLUDED.parsing_failed_amount,
                            counterparty = EXCLUDED.counterparty,
                            account_hint = EXCLUDED.account_hint,
                            memo = EXCLUDED.memo,
                            raw_extra = EXCLUDED.raw_extra,
                            created_at = now()
                        """,
                        (
                            batch_id,
                            source_id,
                            src_id,
                            source_file,
                            sheet_name,
                            row_number,
                            tx_date,
                            failed_date,
                            amount,
                            failed_amount,
                            None if _is_blank(counterparty_val) else str(counterparty_val),
                            None if _is_blank(account_val) else str(account_val),
                            None if _is_blank(memo_val) else str(memo_val),
                            Jsonb(raw_extra),
                        ),
                    )

                row_count += 1

    logger.info(
        "build_raw_done source_id=%s row_count=%s parsing_failed_date_count=%s parsing_failed_amount_count=%s",
        source_id,
        row_count,
        parsing_failed_date_count,
        parsing_failed_amount_count,
    )

    return RawBuildResult(
        source_id=source_id,
        batch_id=batch_id,
        row_count=row_count,
        parsing_failed_date_count=parsing_failed_date_count,
        parsing_failed_amount_count=parsing_failed_amount_count,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build raw layer from src.source_object")
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--env-path", default=None)
    parser.add_argument("--dsn", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_build_raw(
        source_id=args.source_id,
        batch_id=args.batch_id,
        config_dir=args.config_dir,
        env_path=args.env_path,
        dsn=args.dsn,
    )
    print(
        f"pipeline=raw source_id={result.source_id} batch_id={result.batch_id} "
        f"row_count={result.row_count} parsing_failed_date_count={result.parsing_failed_date_count} "
        f"parsing_failed_amount_count={result.parsing_failed_amount_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
