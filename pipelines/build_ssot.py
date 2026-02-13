from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from core.config import load_runtime_config
from core.db import connect_db, execute_sql_file
from core.logger import get_logger


@dataclass(frozen=True)
class SsotBuildResult:
    source_id: str
    batch_id: str
    journal_count: int
    journal_line_count: int
    mapped_count: int


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    return isinstance(value, str) and value.strip() == ""


def _match_rule(rule: dict[str, Any], *, memo: str, counterparty: str, account_hint: str) -> bool:
    field_name = str(rule.get("when_field", "memo"))
    operator = str(rule.get("operator", "contains")).lower()
    target_value = str(rule.get("match_value", ""))

    source_map = {
        "memo": memo,
        "counterparty": counterparty,
        "account": account_hint,
        "account_hint": account_hint,
    }
    field_value = source_map.get(field_name, "")

    if operator == "equals":
        return field_value == target_value
    if operator == "contains":
        return target_value in field_value
    return False


def _sync_reference_data(conn, mappings: dict[str, Any]) -> tuple[str, str]:
    defaults = mappings.get("defaults") or {}
    offset_code = str(defaults.get("offset_account_code", "9999"))
    offset_name = str(defaults.get("offset_account_name", "Unclassified Offset"))
    rules = mappings.get("account_rules") or []

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ref.account (account_code, account_name, active)
            VALUES (%s, %s, true)
            ON CONFLICT (account_code)
            DO UPDATE SET account_name = EXCLUDED.account_name, active = true
            """,
            (offset_code, offset_name),
        )

        for rule in rules:
            account_code = str(rule.get("account_code"))
            account_name = str(rule.get("account_name", account_code))
            cur.execute(
                """
                INSERT INTO ref.account (account_code, account_name, active)
                VALUES (%s, %s, true)
                ON CONFLICT (account_code)
                DO UPDATE SET account_name = EXCLUDED.account_name, active = true
                """,
                (account_code, account_name),
            )

            cur.execute(
                """
                INSERT INTO ref.mapping_rule (
                    rule_name, priority, when_field, operator, match_value, account_code, active
                ) VALUES (%s, %s, %s, %s, %s, %s, true)
                ON CONFLICT (rule_name)
                DO UPDATE SET
                    priority = EXCLUDED.priority,
                    when_field = EXCLUDED.when_field,
                    operator = EXCLUDED.operator,
                    match_value = EXCLUDED.match_value,
                    account_code = EXCLUDED.account_code,
                    active = true
                """,
                (
                    str(rule.get("rule_name")),
                    int(rule.get("priority", 9999)),
                    str(rule.get("when_field", "memo")),
                    str(rule.get("operator", "contains")),
                    str(rule.get("match_value", "")),
                    account_code,
                ),
            )

    return offset_code, offset_name


def _resolve_counterparty_id(conn, counterparty: str | None) -> int | None:
    if counterparty is None or _is_blank(counterparty):
        return None

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ref.counterparty (counterparty_name, active)
            VALUES (%s, true)
            ON CONFLICT (counterparty_name)
            DO UPDATE SET active = true
            RETURNING id
            """,
            (counterparty,),
        )
        return int(cur.fetchone()[0])


def run_build_ssot(
    *,
    source_id: str,
    batch_id: str,
    config_dir: str = "configs",
    env_path: str | None = None,
    dsn: str | None = None,
) -> SsotBuildResult:
    cfg = load_runtime_config(config_dir=config_dir, env_path=env_path)
    mappings = cfg.mappings

    logger = get_logger(__name__, batch_id=batch_id)
    ddl_dir = cfg.project_root / "db" / "ddl"

    journal_count = 0
    journal_line_count = 0
    mapped_count = 0

    with connect_db(dsn) as conn:
        with conn.transaction():
            execute_sql_file(conn, ddl_dir / "00_schema.sql")
            execute_sql_file(conn, ddl_dir / "30_ref.sql")
            execute_sql_file(conn, ddl_dir / "40_ssot.sql")
            offset_code, _ = _sync_reference_data(conn, mappings)

            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM ssot.journal WHERE batch_id = %s AND source_id = %s",
                    (batch_id, source_id),
                )
                existing_journal_ids = [int(row[0]) for row in cur.fetchall()]
                if existing_journal_ids:
                    cur.execute(
                        "DELETE FROM ssot.journal_line WHERE journal_id = ANY(%s)",
                        (existing_journal_ids,),
                    )
                    cur.execute(
                        "DELETE FROM ssot.journal WHERE id = ANY(%s)",
                        (existing_journal_ids,),
                    )

                cur.execute(
                    """
                    SELECT id, source_object_id, tx_date, amount, counterparty, account_hint, memo
                    FROM raw.raw_record
                    WHERE batch_id = %s AND source_id = %s
                    ORDER BY id
                    """,
                    (batch_id, source_id),
                )
                raw_rows = cur.fetchall()

                cur.execute(
                    """
                    SELECT id, priority, when_field, operator, match_value, account_code
                    FROM ref.mapping_rule
                    WHERE active = true
                    ORDER BY priority ASC, id ASC
                    """
                )
                rules = [
                    {
                        "id": int(r[0]),
                        "priority": int(r[1]),
                        "when_field": str(r[2]),
                        "operator": str(r[3]),
                        "match_value": str(r[4]),
                        "account_code": str(r[5]),
                    }
                    for r in cur.fetchall()
                ]

            for raw_id, source_object_id, tx_date, amount, counterparty, account_hint, memo in raw_rows:
                memo_text = "" if memo is None else str(memo)
                counterparty_text = "" if counterparty is None else str(counterparty)
                account_hint_text = "" if account_hint is None else str(account_hint)

                matched_rule: dict[str, Any] | None = None
                for rule in rules:
                    if _match_rule(
                        rule,
                        memo=memo_text,
                        counterparty=counterparty_text,
                        account_hint=account_hint_text,
                    ):
                        matched_rule = rule
                        break

                primary_account_code = matched_rule["account_code"] if matched_rule else offset_code
                if matched_rule:
                    mapped_count += 1

                amount_value = Decimal("0") if amount is None else Decimal(amount)
                amount_abs = abs(amount_value)

                if amount_value >= 0:
                    dr_1, cr_1 = amount_abs, Decimal("0")
                    dr_2, cr_2 = Decimal("0"), amount_abs
                else:
                    dr_1, cr_1 = Decimal("0"), amount_abs
                    dr_2, cr_2 = amount_abs, Decimal("0")

                counterparty_id = _resolve_counterparty_id(conn, counterparty_text if counterparty_text else None)

                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO ssot.journal (batch_id, source_id, source_object_id, tx_date, memo)
                        VALUES (%s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (batch_id, source_id, source_object_id, tx_date, memo_text or None),
                    )
                    journal_id = int(cur.fetchone()[0])

                    cur.execute(
                        """
                        INSERT INTO ssot.journal_line (
                            journal_id, line_no, account_code, dr_amount, cr_amount,
                            counterparty_id, raw_record_id, mapping_rule_id
                        ) VALUES (%s, 1, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            journal_id,
                            primary_account_code,
                            dr_1,
                            cr_1,
                            counterparty_id,
                            raw_id,
                            matched_rule["id"] if matched_rule else None,
                        ),
                    )
                    cur.execute(
                        """
                        INSERT INTO ssot.journal_line (
                            journal_id, line_no, account_code, dr_amount, cr_amount,
                            counterparty_id, raw_record_id, mapping_rule_id
                        ) VALUES (%s, 2, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            journal_id,
                            offset_code,
                            dr_2,
                            cr_2,
                            counterparty_id,
                            raw_id,
                            None,
                        ),
                    )

                journal_count += 1
                journal_line_count += 2

    logger.info(
        "build_ssot_done source_id=%s journal_count=%s journal_line_count=%s mapped_count=%s",
        source_id,
        journal_count,
        journal_line_count,
        mapped_count,
    )

    return SsotBuildResult(
        source_id=source_id,
        batch_id=batch_id,
        journal_count=journal_count,
        journal_line_count=journal_line_count,
        mapped_count=mapped_count,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build SSOT from raw layer")
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--env-path", default=None)
    parser.add_argument("--dsn", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_build_ssot(
        source_id=args.source_id,
        batch_id=args.batch_id,
        config_dir=args.config_dir,
        env_path=args.env_path,
        dsn=args.dsn,
    )
    print(
        f"pipeline=ssot source_id={result.source_id} batch_id={result.batch_id} "
        f"journal_count={result.journal_count} journal_line_count={result.journal_line_count} "
        f"mapped_count={result.mapped_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
