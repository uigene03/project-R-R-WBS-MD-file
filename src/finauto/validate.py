from __future__ import annotations

import csv
import json
import subprocess
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from psycopg import sql

from .db import connect_db, execute_sql_file
from .settings import AppSettings
from .simple_yaml import parse_yaml_like

try:
    import yaml  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - optional dependency
    yaml = None


class DataContractValidationError(RuntimeError):
    """Raised when validation execution fails."""


@dataclass(frozen=True)
class ValidationMetric:
    cc_id: str
    scope: str
    check_item: str
    metric_name: str
    metric_value: int
    evidence_file: str


def _write_csv(path: Path, fieldnames: List[str], rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _read_yaml_like(path: Path) -> Dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        if yaml is not None:
            data = yaml.safe_load(raw) or {}
        else:
            data = parse_yaml_like(raw)
    if not isinstance(data, dict):
        raise ValueError(f"validation config must be a mapping: {path}")
    return data


def _load_validation_config(settings: AppSettings) -> Tuple[Dict[str, Any], Path]:
    if isinstance(settings.project_config.get("checks"), list):
        return settings.project_config, settings.project_config_path

    raw_path = settings.project_config.get("validation_config_path", "configs/validation.yaml")
    cfg_path = Path(str(raw_path))
    if not cfg_path.is_absolute():
        cfg_path = settings.project_root / cfg_path
    cfg_path = cfg_path.resolve()

    if not cfg_path.exists():
        raise FileNotFoundError(f"validation config not found: {cfg_path}")

    return _read_yaml_like(cfg_path), cfg_path


def _validation_rules(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks = config.get("checks")
    if not isinstance(checks, list):
        raise ValueError("validation config must include checks list")

    normalized: List[Dict[str, Any]] = []
    for row in checks:
        if not isinstance(row, dict):
            raise ValueError("each validation check must be a mapping")
        cc_id = str(row.get("cc_id", "")).strip()
        metric_name = str(row.get("metric_name", "")).strip()
        if not cc_id or not metric_name:
            raise ValueError("validation check must include cc_id and metric_name")
        normalized.append(
            {
                "cc_id": cc_id,
                "scope": str(row.get("scope", "")).strip(),
                "check_item": str(row.get("check_item", "")).strip(),
                "metric_name": metric_name,
                "expected": int(row.get("expected", 0)),
            }
        )
    return normalized


def _expected_value(
    rules: List[Dict[str, Any]],
    *,
    cc_id: str,
    scope: str,
    check_item: str,
    metric_name: str,
) -> int:
    for rule in rules:
        if rule["cc_id"] != cc_id:
            continue
        if rule["metric_name"] != metric_name:
            continue

        rule_scope = str(rule.get("scope", "")).strip()
        if rule_scope and rule_scope != "source" and rule_scope != scope:
            continue

        rule_check_item = str(rule.get("check_item", "")).strip()
        if rule_check_item and rule_check_item not in {"null_not_allowed", check_item}:
            continue

        return int(rule["expected"])

    if metric_name == "exists_flag":
        return 1
    return 0


def _new_evidence_dir(project_root: Path) -> Path:
    base_dir = project_root / "outputs" / "evidence"
    base_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    candidate = base_dir / f"{stamp}_contract_validation"
    if not candidate.exists():
        candidate.mkdir(parents=True, exist_ok=False)
        return candidate

    idx = 1
    while True:
        candidate = base_dir / f"{stamp}_contract_validation_{idx:02d}"
        if not candidate.exists():
            candidate.mkdir(parents=True, exist_ok=False)
            return candidate
        idx += 1


def _git_commit_hash(project_root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=project_root,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return "N/A"
    if proc.returncode != 0:
        return "N/A"
    return proc.stdout.strip() or "N/A"


def _write_run_meta(
    path: Path,
    *,
    git_hash: str,
    executed_at: str,
    db_schema: str,
    db_name: str,
    source_table: str,
    executor: str,
    approval_id: str,
    run_id: str,
) -> None:
    lines = [
        f"git_commit_hash={git_hash}",
        f"executed_at={executed_at}",
        f"db_schema={db_schema}",
        f"db_name={db_name}",
        f"source_table={source_table}",
        f"executor={executor}",
        f"approval_id={approval_id}",
        f"run_id={run_id}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_validate(
    *,
    settings: AppSettings,
    approval_id: str,
    run_id: str,
    dsn: str | None = None,
    sql_path: str | Path = "sql/validate.sql",
) -> Dict[str, Any]:
    logs: List[str] = []
    evidence_dir = _new_evidence_dir(settings.project_root)
    query_results_dir = evidence_dir / "query_results"
    query_results_dir.mkdir(parents=True, exist_ok=True)
    validate_output_path = evidence_dir / "validate_output.txt"
    cc_results_path = evidence_dir / "cc_results.csv"
    run_meta_path = evidence_dir / "run_meta.txt"

    def log_stdout(message: str) -> None:
        logs.append(f"[STDOUT] {datetime.now().isoformat()} {message}")

    def log_stderr(message: str) -> None:
        logs.append(f"[STDERR] {datetime.now().isoformat()} {message}")

    target_sql = Path(sql_path)
    if not target_sql.is_absolute():
        target_sql = settings.project_root / target_sql
    target_sql = target_sql.resolve()
    if not target_sql.exists():
        raise FileNotFoundError(f"SQL file not found: {target_sql}")

    log_stdout(f"validate_start sql={target_sql}")

    config, config_path = _load_validation_config(settings)
    rules = _validation_rules(config)
    log_stdout(f"validation_config_loaded path={config_path}")

    ledger_cfg = settings.ledger_config
    source_schema = str(ledger_cfg.get("source_schema", "raw"))
    source_table = str(ledger_cfg.get("source_table", "records"))
    ssot_schema = str(config.get("ssot_schema", "marts"))
    ssot_view = str(config.get("ssot_view", "v_ssot_ledger_normalized"))

    git_hash = _git_commit_hash(settings.project_root)
    executed_at = datetime.now().isoformat()
    db_name = "unknown"
    _write_run_meta(
        run_meta_path,
        git_hash=git_hash,
        executed_at=executed_at,
        db_schema=source_schema,
        db_name=db_name,
        source_table=f"{source_schema}.{source_table}",
        executor="Human B",
        approval_id=approval_id,
        run_id=run_id,
    )
    log_stdout(f"run_meta_written path={run_meta_path}")

    try:
        with connect_db(dsn=dsn, dsn_env=settings.db_dsn_env) as conn:
            db_name = str(conn.info.dbname or "unknown")
            log_stdout(f"db_connected name={db_name} source_table={source_schema}.{source_table}")
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL finauto.source_schema = %s", (source_schema,))
                    cur.execute("SET LOCAL finauto.source_table = %s", (source_table,))
                    cur.execute("SET LOCAL finauto.ssot_schema = %s", (ssot_schema,))
                    cur.execute("SET LOCAL finauto.ssot_view = %s", (ssot_view,))
                    cur.execute("DROP VIEW IF EXISTS temp_validation_target")
                    cur.execute(
                        sql.SQL("CREATE TEMP VIEW temp_validation_target AS SELECT * FROM {}.{}").format(
                            sql.Identifier(source_schema),
                            sql.Identifier(source_table),
                        )
                    )
                log_stdout("temp_validation_target_created")

                execute_sql_file(conn=conn, sql_file_path=target_sql)
                log_stdout("validate_sql_executed")

                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT cc_id, scope, check_item, metric_name, metric_value, evidence_file
                        FROM temp_validation_metrics
                        ORDER BY cc_id, scope, check_item, metric_name, evidence_file
                        """
                    )
                    fetched = cur.fetchall()

            metrics = [
                ValidationMetric(
                    cc_id=str(row[0]),
                    scope=str(row[1]),
                    check_item=str(row[2]),
                    metric_name=str(row[3]),
                    metric_value=int(row[4]),
                    evidence_file=str(row[5]),
                )
                for row in fetched
            ]
            if not metrics:
                raise DataContractValidationError("temp_validation_metrics is empty")
            log_stdout(f"metrics_loaded count={len(metrics)}")

    except Exception:
        log_stderr("validation_execution_failed")
        log_stderr(traceback.format_exc().rstrip())
        _write_run_meta(
            run_meta_path,
            git_hash=git_hash,
            executed_at=executed_at,
            db_schema=source_schema,
            db_name=db_name,
            source_table=f"{source_schema}.{source_table}",
            executor="Human B",
            approval_id=approval_id,
            run_id=run_id,
        )
        validate_output_path.write_text("\n".join(logs) + "\n", encoding="utf-8")
        raise

    _write_run_meta(
        run_meta_path,
        git_hash=git_hash,
        executed_at=executed_at,
        db_schema=source_schema,
        db_name=db_name,
        source_table=f"{source_schema}.{source_table}",
        executor="Human B",
        approval_id=approval_id,
        run_id=run_id,
    )

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for metric in metrics:
        grouped.setdefault(metric.evidence_file, []).append(
            {
                "cc_id": metric.cc_id,
                "scope": metric.scope,
                "check_item": metric.check_item,
                "metric_name": metric.metric_name,
                "metric_value": metric.metric_value,
            }
        )

    for file_name, rows in grouped.items():
        _write_csv(
            query_results_dir / file_name,
            ["cc_id", "scope", "check_item", "metric_name", "metric_value"],
            rows,
        )
    log_stdout(f"query_results_written files={len(grouped)}")

    cc_rows: List[Dict[str, Any]] = []
    fail_files: List[str] = []
    for metric in metrics:
        expected = _expected_value(
            rules,
            cc_id=metric.cc_id,
            scope=metric.scope,
            check_item=metric.check_item,
            metric_name=metric.metric_name,
        )
        result = "PASS" if metric.metric_value == expected else "FAIL"
        evidence_file = f"query_results/{metric.evidence_file}"
        if result == "FAIL":
            fail_files.append(evidence_file)
        cc_rows.append(
            {
                "cc_id": metric.cc_id,
                "scope": metric.scope,
                "check_item": metric.check_item,
                "metric_name": metric.metric_name,
                "metric_value": metric.metric_value,
                "expected": expected,
                "result": result,
                "evidence_file": evidence_file,
            }
        )

    _write_csv(
        cc_results_path,
        ["cc_id", "scope", "check_item", "metric_name", "metric_value", "expected", "result", "evidence_file"],
        cc_rows,
    )
    log_stdout(f"cc_results_written path={cc_results_path} rows={len(cc_rows)}")

    validate_output_path.write_text("\n".join(logs) + "\n", encoding="utf-8")

    return {
        "command": "validate",
        "approval_id": approval_id,
        "run_id": run_id,
        "sql_file": str(target_sql),
        "evidence_dir": str(evidence_dir),
        "cc_results": str(cc_results_path),
        "fail_evidence_files": sorted(set(fail_files)),
    }
