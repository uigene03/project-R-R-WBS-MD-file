from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple


class DuplicateKeyError(RuntimeError):
    """Raised when uniqueness candidate keys are duplicated in a batch."""


def _serialize_key(record: Dict[str, Any], key_cols: Sequence[str]) -> Tuple[Any, ...]:
    values: List[Any] = []
    for col in key_cols:
        if col not in record:
            raise KeyError(f"Uniqueness key column is missing in record: {col}")
        values.append(record[col])
    return tuple(values)


def check_uniqueness_and_write_errors(
    records: Iterable[Dict[str, Any]],
    uniqueness_key_candidates: Tuple[Tuple[str, ...], ...],
    errors_csv_path: str | Path,
) -> str:
    record_list = list(records)
    if not uniqueness_key_candidates:
        return "SKIPPED_NO_KEYS"

    errors: List[Dict[str, Any]] = []
    for key_cols in uniqueness_key_candidates:
        grouped: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
        for record in record_list:
            key = _serialize_key(record, key_cols)
            grouped.setdefault(key, []).append(record)

        for key_values, grouped_records in grouped.items():
            if len(grouped_records) <= 1:
                continue
            for record in grouped_records:
                errors.append(
                    {
                        "error_type": "duplicate_uniqueness_candidate_key",
                        "key_columns": "|".join(key_cols),
                        "key_values": "|".join("" if value is None else str(value) for value in key_values),
                        "source_file": record.get("source_file", ""),
                        "sheet_name": record.get("sheet_name", ""),
                        "row_number": record.get("row_number", ""),
                        "record_json": json.dumps(record, ensure_ascii=False, default=str),
                    }
                )

    if errors:
        path = Path(errors_csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "error_type",
            "key_columns",
            "key_values",
            "source_file",
            "sheet_name",
            "row_number",
            "record_json",
        ]
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(errors)
        raise DuplicateKeyError(
            f"Uniqueness candidate key duplicates found: {len(errors)} rows. errors_csv={path}"
        )
    return "PASS"

