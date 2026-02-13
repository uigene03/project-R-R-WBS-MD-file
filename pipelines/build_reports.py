from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Callable

from psycopg.types.json import Jsonb

from core.config import load_runtime_config
from core.db import connect_db, execute_sql_file
from core.logger import get_logger


@dataclass(frozen=True)
class ReportBuildResult:
    batch_id: str
    daily_count: int
    weekly_count: int
    monthly_count: int
    quarterly_count: int
    yearly_count: int


def _to_float(value: Decimal | int | float | None) -> float:
    if value is None:
        return 0.0
    return float(value)


def _month_start(dt: date) -> date:
    return date(dt.year, dt.month, 1)


def _quarter_start(dt: date) -> date:
    month = ((dt.month - 1) // 3) * 3 + 1
    return date(dt.year, month, 1)


def _year_start(dt: date) -> date:
    return date(dt.year, 1, 1)


def _week_start(dt: date) -> date:
    return dt - timedelta(days=dt.weekday())


def _aggregate_period(
    daily_rows: list[dict[str, float | date]],
    period_start_fn: Callable[[date], date],
) -> dict[date, dict[str, float]]:
    grouped: dict[date, dict[str, float]] = {}
    for row in daily_rows:
        period_date = row["period_date"]
        assert isinstance(period_date, date)
        period_start = period_start_fn(period_date)
        bucket = grouped.setdefault(
            period_start,
            {
                "debit_total": 0.0,
                "credit_total": 0.0,
                "net_total": 0.0,
                "ending_net_balance": 0.0,
                "days": 0.0,
            },
        )
        bucket["debit_total"] += float(row["debit_total"])
        bucket["credit_total"] += float(row["credit_total"])
        bucket["net_total"] += float(row["net_total"])
        bucket["ending_net_balance"] = float(row["ending_net_balance"])
        bucket["days"] += 1.0
    return grouped


def _insert_period_rows(conn, table_name: str, batch_id: str, definition_version: str, rows: dict[date, dict[str, float]]) -> int:
    count = 0
    for period_start, payload in sorted(rows.items(), key=lambda item: item[0]):
        with conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO rpt.{table_name} (batch_id, period_start, snapshot, definition_version)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (batch_id, period_start)
                DO UPDATE SET
                    snapshot = EXCLUDED.snapshot,
                    definition_version = EXCLUDED.definition_version,
                    created_at = now()
                """,
                (batch_id, period_start, Jsonb(payload), definition_version),
            )
        count += 1
    return count


def run_build_reports(
    *,
    batch_id: str,
    config_dir: str = "configs",
    env_path: str | None = None,
    dsn: str | None = None,
) -> ReportBuildResult:
    cfg = load_runtime_config(config_dir=config_dir, env_path=env_path)
    definition_version = str(cfg.definitions.get("version", "unknown"))
    ddl_dir = cfg.project_root / "db" / "ddl"
    logger = get_logger(__name__, batch_id=batch_id)

    with connect_db(dsn) as conn:
        with conn.transaction():
            execute_sql_file(conn, ddl_dir / "00_schema.sql")
            execute_sql_file(conn, ddl_dir / "50_rpt.sql")

            with conn.cursor() as cur:
                cur.execute("DELETE FROM rpt.daily_report WHERE batch_id = %s", (batch_id,))
                cur.execute("DELETE FROM rpt.weekly_report WHERE batch_id = %s", (batch_id,))
                cur.execute("DELETE FROM rpt.monthly_report WHERE batch_id = %s", (batch_id,))
                cur.execute("DELETE FROM rpt.quarterly_report WHERE batch_id = %s", (batch_id,))
                cur.execute("DELETE FROM rpt.yearly_report WHERE batch_id = %s", (batch_id,))

                cur.execute(
                    """
                    SELECT
                        COALESCE(j.tx_date, j.created_at::date) AS period_date,
                        COALESCE(sum(jl.dr_amount), 0) AS debit_total,
                        COALESCE(sum(jl.cr_amount), 0) AS credit_total,
                        COALESCE(sum(jl.dr_amount - jl.cr_amount), 0) AS net_total
                    FROM ssot.journal j
                    JOIN ssot.journal_line jl ON jl.journal_id = j.id
                    WHERE j.batch_id = %s
                    GROUP BY COALESCE(j.tx_date, j.created_at::date)
                    ORDER BY COALESCE(j.tx_date, j.created_at::date)
                    """,
                    (batch_id,),
                )
                rows = cur.fetchall()

            daily_rows: list[dict[str, float | date]] = []
            running_balance = 0.0
            for period_date, debit_total, credit_total, net_total in rows:
                running_balance += _to_float(net_total)
                payload = {
                    "period_date": period_date,
                    "debit_total": round(_to_float(debit_total), 2),
                    "credit_total": round(_to_float(credit_total), 2),
                    "net_total": round(_to_float(net_total), 2),
                    "ending_net_balance": round(running_balance, 2),
                }
                daily_rows.append(payload)

                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO rpt.daily_report (batch_id, period_date, snapshot, definition_version)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (batch_id, period_date)
                        DO UPDATE SET
                            snapshot = EXCLUDED.snapshot,
                            definition_version = EXCLUDED.definition_version,
                            created_at = now()
                        """,
                        (batch_id, period_date, Jsonb(payload), definition_version),
                    )

            weekly = _aggregate_period(daily_rows, _week_start)
            monthly = _aggregate_period(daily_rows, _month_start)
            quarterly = _aggregate_period(daily_rows, _quarter_start)
            yearly = _aggregate_period(daily_rows, _year_start)

            weekly_count = _insert_period_rows(conn, "weekly_report", batch_id, definition_version, weekly)
            monthly_count = _insert_period_rows(conn, "monthly_report", batch_id, definition_version, monthly)
            quarterly_count = _insert_period_rows(conn, "quarterly_report", batch_id, definition_version, quarterly)
            yearly_count = _insert_period_rows(conn, "yearly_report", batch_id, definition_version, yearly)

    daily_count = len(daily_rows)
    logger.info(
        "build_reports_done batch_id=%s daily=%s weekly=%s monthly=%s quarterly=%s yearly=%s",
        batch_id,
        daily_count,
        weekly_count,
        monthly_count,
        quarterly_count,
        yearly_count,
    )

    return ReportBuildResult(
        batch_id=batch_id,
        daily_count=daily_count,
        weekly_count=weekly_count,
        monthly_count=monthly_count,
        quarterly_count=quarterly_count,
        yearly_count=yearly_count,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build report snapshots from ssot")
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--env-path", default=None)
    parser.add_argument("--dsn", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_build_reports(
        batch_id=args.batch_id,
        config_dir=args.config_dir,
        env_path=args.env_path,
        dsn=args.dsn,
    )
    print(
        f"pipeline=report batch_id={result.batch_id} daily_count={result.daily_count} "
        f"weekly_count={result.weekly_count} monthly_count={result.monthly_count} "
        f"quarterly_count={result.quarterly_count} yearly_count={result.yearly_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
