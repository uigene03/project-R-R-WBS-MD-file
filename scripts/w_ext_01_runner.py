from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from extract.run_extract import run_extract
from finauto.cli import main as finauto_main
from load.run_load import run_load


DEFAULT_SOURCE_PATTERNS: Dict[str, str] = {
    "S01_매입전자계산서목록_xls": "매입전자계산서목록*.xls",
    "S02_매출전자세금계산서목록_xls": "매출전자*.xls",
    "S03_거래처등록_xlsx": "거래처등록.xlsx",
    "S04_청구명세서조회_xls": "청구명세서조회_*.xls",
    "S05_기업은행_거래내역조회_주거래_xlsx": "기업은행 거래내역조회_주거래.xlsx",
    "S06_삼성생명_적립금입출금내역_xls": "삼성생명_적립금 입출금내역조회.xls",
    "S07_우리은행_거래내역조회_xlsx": "우리은행 거래내역조회_*.xlsx",
    "S08_한국투자증권_전체거래내역_xlsx": "한국투자증권 전체거래내역_*.xlsx",
    "S09_계정별원장_xls": "계정별원장_*.xls",
}


def _input_glob(data_root: str, pattern: str) -> str:
    return str(Path(data_root) / "**" / pattern)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="W-EXT-01 + W-LOAD-01 batch runner")
    parser.add_argument("--batch-id")
    parser.add_argument("--data-root", default="data/재경자동화데이터")
    parser.add_argument("--out-dir", default="out")
    parser.add_argument("--source-ids", nargs="*", default=list(DEFAULT_SOURCE_PATTERNS.keys()))
    parser.add_argument("--extract-only", action="store_true")
    parser.add_argument("--load-only", action="store_true")
    parser.add_argument("--strict-missing", action="store_true")
    parser.add_argument("--dsn", default=None)
    parser.add_argument("--schema", default="raw")
    parser.add_argument("--table", default="records")
    parser.add_argument("--on-conflict", choices=("ignore", "error"), default="error")
    parser.add_argument("--chunksize", type=int, default=2000)
    parser.add_argument(
        "--finauto-command",
        choices=("normalize-ledger", "ssot", "classify", "validate", "report"),
    )
    parser.add_argument("--approval-id")
    parser.add_argument("--run-id")
    parser.add_argument("--finauto-config", default="configs/project.yaml")
    parser.add_argument("--normalize-config", default="configs/ledger_normalize.yaml")
    return parser


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.finauto_command:
        if not args.approval_id:
            print("--approval-id is required when --finauto-command is used.")
            return 1
        if not args.run_id:
            print("--run-id is required when --finauto-command is used.")
            return 1
        finauto_argv = [
            args.finauto_command,
            "--approval-id",
            args.approval_id,
            "--run-id",
            args.run_id,
            "--config",
            args.finauto_config,
        ]
        if args.dsn:
            finauto_argv.extend(["--dsn", args.dsn])
        if args.finauto_command == "normalize-ledger":
            finauto_argv.extend(["--normalize-config", args.normalize_config])
        return finauto_main(finauto_argv)

    if not args.batch_id:
        print("--batch-id is required unless --finauto-command is used.")
        return 1

    if args.extract_only and args.load_only:
        print("Cannot use --extract-only and --load-only together.")
        return 1

    failed: List[str] = []
    skipped: List[str] = []
    loaded: List[str] = []

    for source_id in args.source_ids:
        pattern = DEFAULT_SOURCE_PATTERNS.get(source_id)
        if not pattern:
            failed.append(source_id)
            print(f"source_id={source_id} status=FAIL reason=unknown_source_id")
            continue

        input_glob = _input_glob(args.data_root, pattern)
        if args.load_only:
            records_csv_path = Path(args.out_dir) / source_id / args.batch_id / "records.csv"
            if not records_csv_path.exists():
                message = f"records.csv not found: {records_csv_path}"
                if args.strict_missing:
                    failed.append(source_id)
                    print(f"source_id={source_id} status=FAIL stage=load reason={message}")
                else:
                    skipped.append(source_id)
                    print(f"source_id={source_id} status=SKIP stage=load reason={message}")
                continue
        else:
            try:
                records_csv_path = run_extract(
                    source_id=source_id,
                    input_glob_pattern=input_glob,
                    out_dir=args.out_dir,
                    batch_id=args.batch_id,
                )
            except FileNotFoundError as exc:
                if args.strict_missing:
                    failed.append(source_id)
                    print(f"source_id={source_id} status=FAIL reason={exc}")
                else:
                    skipped.append(source_id)
                    print(f"source_id={source_id} status=SKIP reason={exc}")
                continue
            except Exception as exc:  # noqa: BLE001
                failed.append(source_id)
                print(f"source_id={source_id} status=FAIL stage=extract reason={exc}")
                continue

            if args.extract_only:
                print(f"source_id={source_id} status=OK stage=extract records_csv_path={records_csv_path}")
                continue

        try:
            result = run_load(
                source_id=source_id,
                batch_id=args.batch_id,
                records_csv=str(records_csv_path),
                out_dir=args.out_dir,
                dsn=args.dsn,
                schema=args.schema,
                table=args.table,
                on_conflict=args.on_conflict,
                chunksize=args.chunksize,
            )
            loaded.append(source_id)
            print(
                f"source_id={source_id} status=OK stage=load "
                f"inserted_count={result.inserted_count} conflict_count={result.conflict_count}"
            )
        except Exception as exc:  # noqa: BLE001
            failed.append(source_id)
            print(f"source_id={source_id} status=FAIL stage=load reason={exc}")

    print(
        "batch_id={batch_id} summary loaded={loaded} skipped={skipped} failed={failed}".format(
            batch_id=args.batch_id,
            loaded=len(loaded),
            skipped=len(skipped),
            failed=len(failed),
        )
    )

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
