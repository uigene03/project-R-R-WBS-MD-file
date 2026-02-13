from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .db import connect_db, execute_sql_file
from .settings import AppSettings



def run_classify(
    *,
    settings: AppSettings,
    approval_id: str,
    run_id: str,
    dsn: str | None = None,
    sql_path: str | Path = "sql/classify_apply.sql",
) -> Dict[str, Any]:
    target_sql = Path(sql_path)
    if not target_sql.is_absolute():
        target_sql = settings.project_root / target_sql

    with connect_db(dsn=dsn, dsn_env=settings.db_dsn_env) as conn:
        with conn.transaction():
            execute_sql_file(conn=conn, sql_file_path=target_sql)

    return {
        "command": "classify",
        "approval_id": approval_id,
        "run_id": run_id,
        "sql_file": str(target_sql),
    }
