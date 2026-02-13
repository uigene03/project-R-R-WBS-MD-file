from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from .db import connect_db, execute_sql_file
from .settings import AppSettings



def run_report(
    *,
    settings: AppSettings,
    approval_id: str,
    run_id: str,
    dsn: str | None = None,
    sql_path: str | Path = "sql/report_views.sql",
) -> Dict[str, Any]:
    target_sql = Path(sql_path)
    if not target_sql.is_absolute():
        target_sql = settings.project_root / target_sql

    with connect_db(dsn=dsn, dsn_env=settings.db_dsn_env) as conn:
        with conn.transaction():
            execute_sql_file(conn=conn, sql_file_path=target_sql)

    report_file = settings.report_dir / f"{run_id}.json"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_payload = {
        "approval_id": approval_id,
        "run_id": run_id,
        "status": "ok",
        "sql_file": str(target_sql),
    }
    report_file.write_text(json.dumps(report_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "command": "report",
        "approval_id": approval_id,
        "run_id": run_id,
        "sql_file": str(target_sql),
        "report_file": str(report_file),
    }
