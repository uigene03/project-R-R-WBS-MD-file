from __future__ import annotations

import argparse
import csv
import fnmatch
import glob
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .contract import META_FIELDS, SourceContract, get_source_contract
from .normalize import normalize_records
from .readers import read_records_from_file
from .validate import DuplicateKeyError, check_uniqueness_and_write_errors


def _resolve_input_files(input_glob: str) -> List[Path]:
    matched = sorted(Path(path) for path in glob.glob(input_glob, recursive=True))
    if matched:
        return matched

    # macOS NFD/NFC 경로 차이 대응: 정규화 매칭 fallback.
    wildcard_positions = [
        pos
        for pos in (input_glob.find("*"), input_glob.find("?"), input_glob.find("["))
        if pos != -1
    ]
    if wildcard_positions:
        root_hint = input_glob[: min(wildcard_positions)]
    else:
        root_hint = input_glob
    root = Path(root_hint).parent if Path(root_hint).suffix else Path(root_hint or ".")
    if not root.exists():
        root = Path(".")

    pattern_norm = unicodedata.normalize("NFC", input_glob)
    pattern_abs_norm = unicodedata.normalize("NFC", str(Path(input_glob).resolve()))
    fallback: List[Path] = []
    for candidate in root.rglob("*"):
        if not candidate.is_file():
            continue
        candidate_norm = unicodedata.normalize("NFC", str(candidate))
        candidate_abs_norm = unicodedata.normalize("NFC", str(candidate.resolve()))
        if fnmatch.fnmatch(candidate_norm, pattern_norm) or fnmatch.fnmatch(
            candidate_abs_norm, pattern_abs_norm
        ):
            fallback.append(candidate)
    return sorted(set(fallback))


def _fieldnames_for_records(records: Iterable[Dict[str, Any]]) -> List[str]:
    fieldnames = list(META_FIELDS)
    seen = set(fieldnames)
    for record in records:
        for key in record.keys():
            if key in seen:
                continue
            seen.add(key)
            fieldnames.append(key)
    return fieldnames


def _write_records_csv(records: List[Dict[str, Any]], records_csv_path: Path) -> None:
    records_csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = _fieldnames_for_records(records)
    with records_csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for record in records:
            writer.writerow(record)


def run_extract(
    source_id: str,
    input_glob_pattern: str,
    out_dir: str,
    batch_id: str,
) -> Path:
    contract: SourceContract = get_source_contract(source_id)
    input_files = _resolve_input_files(input_glob_pattern)
    if not input_files:
        raise FileNotFoundError(f"No input files matched: {input_glob_pattern}")

    all_records: List[Dict[str, Any]] = []
    sheet_stats: List[Dict[str, Any]] = []

    for source_file in input_files:
        for sheet_result in read_records_from_file(source_file=source_file, contract=contract):
            normalized_records, failed_date_count = normalize_records(
                records=sheet_result.records,
                date_candidates=contract.date_candidates,
                number_candidates=contract.number_candidates,
            )

            row_count = len(normalized_records)
            failed_rate = (failed_date_count / row_count) if row_count else 0.0
            all_records.extend(normalized_records)
            sheet_stats.append(
                {
                    "source_id": source_id,
                    "file": str(source_file),
                    "sheet": sheet_result.sheet_name,
                    "row_count": row_count,
                    "parsing_failed_date_rate": failed_rate,
                }
            )

    out_base = Path(out_dir) / source_id / batch_id
    records_csv_path = out_base / "records.csv"
    errors_csv_path = out_base / "errors.csv"
    if errors_csv_path.exists():
        errors_csv_path.unlink()

    uniqueness_result = "PASS"
    try:
        uniqueness_result = check_uniqueness_and_write_errors(
            records=all_records,
            uniqueness_key_candidates=contract.uniqueness_key_candidates,
            errors_csv_path=errors_csv_path,
        )
    except DuplicateKeyError:
        uniqueness_result = "FAIL"
        for stat in sheet_stats:
            print(
                "source_id={source_id} file={file} sheet={sheet} row_count={row_count} "
                "parsing_failed_date_rate={rate:.6f} uniqueness_check_result={uniq}".format(
                    source_id=stat["source_id"],
                    file=stat["file"],
                    sheet=stat["sheet"],
                    row_count=stat["row_count"],
                    rate=stat["parsing_failed_date_rate"],
                    uniq=uniqueness_result,
                )
            )
        raise

    _write_records_csv(all_records, records_csv_path)
    for stat in sheet_stats:
        print(
            "source_id={source_id} file={file} sheet={sheet} row_count={row_count} "
            "parsing_failed_date_rate={rate:.6f} uniqueness_check_result={uniq}".format(
                source_id=stat["source_id"],
                file=stat["file"],
                sheet=stat["sheet"],
                row_count=stat["row_count"],
                rate=stat["parsing_failed_date_rate"],
                uniq=uniqueness_result,
            )
        )
    return records_csv_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="W-EXT-01 Excel extract worker")
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--input-glob", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--batch-id", required=True)
    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        run_extract(
            source_id=args.source_id,
            input_glob_pattern=args.input_glob,
            out_dir=args.out_dir,
            batch_id=args.batch_id,
        )
    except DuplicateKeyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
