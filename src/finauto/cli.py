from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict

from .classify import run_classify
from .evidence import utc_now_iso, write_evidence
from .normalize_ledger import run_normalize_ledger
from .report import run_report
from .settings import AppSettings, load_settings
from .ssot import run_ssot
from .validate import run_validate



def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--approval-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--config", default="configs/project.yaml")
    parser.add_argument("--dsn", default=None)



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="finauto Ultra-Lean v2 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_normalize = sub.add_parser("normalize-ledger", help="normalize ledger text by yaml rules")
    _add_common_args(p_normalize)
    p_normalize.add_argument("--normalize-config", default="configs/ledger_normalize.yaml")

    p_ssot = sub.add_parser("ssot", help="run SSOT SQL")
    _add_common_args(p_ssot)
    p_ssot.add_argument("--sql-path", default="sql/ssot_build.sql")

    p_classify = sub.add_parser("classify", help="run classify SQL")
    _add_common_args(p_classify)
    p_classify.add_argument("--sql-path", default="sql/classify_apply.sql")

    p_validate = sub.add_parser("validate", help="run validate SQL")
    _add_common_args(p_validate)
    p_validate.add_argument("--sql-path", default="sql/validate.sql")

    p_report = sub.add_parser("report", help="run report SQL")
    _add_common_args(p_report)
    p_report.add_argument("--sql-path", default="sql/report_views.sql")

    return parser



def _write_failure_evidence(
    command: str,
    approval_id: str,
    run_id: str,
    settings: AppSettings | None,
    reason: str,
) -> Path:
    evidence_dir = settings.evidence_dir if settings is not None else Path("outputs/evidence")
    payload = {
        "command": command,
        "approval_id": approval_id,
        "run_id": run_id,
        "status": "FAIL",
        "generated_at": utc_now_iso(),
        "reason": reason,
    }
    return write_evidence(evidence_dir=evidence_dir, run_id=run_id, payload=payload)



def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    settings: AppSettings | None = None
    command = str(args.command)
    approval_id = str(args.approval_id)
    run_id = str(args.run_id)

    try:
        settings = load_settings(args.config)

        if command == "normalize-ledger":
            result = run_normalize_ledger(
                settings=settings,
                approval_id=approval_id,
                run_id=run_id,
                normalize_config_path=args.normalize_config,
                dsn=args.dsn,
            )
        elif command == "ssot":
            result = run_ssot(
                settings=settings,
                approval_id=approval_id,
                run_id=run_id,
                dsn=args.dsn,
                sql_path=args.sql_path,
            )
        elif command == "classify":
            result = run_classify(
                settings=settings,
                approval_id=approval_id,
                run_id=run_id,
                dsn=args.dsn,
                sql_path=args.sql_path,
            )
        elif command == "validate":
            result = run_validate(
                settings=settings,
                approval_id=approval_id,
                run_id=run_id,
                dsn=args.dsn,
                sql_path=args.sql_path,
            )
        elif command == "report":
            result = run_report(
                settings=settings,
                approval_id=approval_id,
                run_id=run_id,
                dsn=args.dsn,
                sql_path=args.sql_path,
            )
        else:
            raise ValueError(f"Unsupported command: {command}")

        evidence_payload: Dict[str, Any] = {
            "status": "OK",
            "generated_at": utc_now_iso(),
            **result,
        }
        evidence_path = write_evidence(settings.evidence_dir, run_id=run_id, payload=evidence_payload)
        print(f"command={command} status=OK evidence={evidence_path}")
        return 0

    except Exception as exc:  # noqa: BLE001
        evidence_path = _write_failure_evidence(
            command=command,
            approval_id=approval_id,
            run_id=run_id,
            settings=settings,
            reason=str(exc),
        )
        print(f"command={command} status=FAIL evidence={evidence_path} reason={exc}", file=sys.stderr)
        return 1
