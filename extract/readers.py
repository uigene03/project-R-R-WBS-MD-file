from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Sequence

import pandas as pd

from .contract import META_FIELDS, SourceContract


@dataclass
class SheetReadResult:
    sheet_name: str
    records: List[Dict[str, Any]]
    original_headers: List[List[str]]
    headers: List[List[str]]


def _engine_for_path(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".xls":
        return "xlrd"
    if suffix == ".xlsx":
        return "openpyxl"
    raise ValueError(f"Unsupported file extension: {path}")


def _col_to_index(col: str) -> int:
    value = 0
    for ch in col.upper():
        if not ("A" <= ch <= "Z"):
            raise ValueError(f"Invalid column letter: {col}")
        value = value * 26 + (ord(ch) - ord("A") + 1)
    return value - 1


def _is_empty_cell(value: Any) -> bool:
    if pd.isna(value):
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return False


def _header_cell_to_text(value: Any) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def _dedupe_headers(headers: Sequence[str]) -> List[str]:
    counts: Dict[str, int] = {}
    used: set[str] = set()
    deduped: List[str] = []

    for header in headers:
        count = counts.get(header, 0) + 1
        candidate = header if count == 1 else f"{header}__{count}"
        while candidate in used:
            count += 1
            candidate = f"{header}__{count}"
        counts[header] = count
        used.add(candidate)
        deduped.append(candidate)
    return deduped


def _select_target_sheets(sheet_names: Sequence[str], contract: SourceContract) -> List[str]:
    mode = contract.sheet_rule.mode
    if mode == "single_first":
        if not sheet_names:
            raise ValueError("Workbook has no sheets.")
        return [sheet_names[0]]
    if mode == "fixed_name":
        wanted = contract.sheet_rule.names[0]
        if wanted not in sheet_names:
            raise ValueError(f"Required sheet is missing: {wanted}")
        return [wanted]
    if mode in {"named_subset", "month_existing"}:
        wanted = list(contract.sheet_rule.names)
        selected = [name for name in wanted if name in sheet_names]
        if not selected:
            raise ValueError(f"No required sheets found from: {wanted}")
        return selected
    if mode == "all":
        return list(sheet_names)
    raise ValueError(f"Unsupported sheet mode: {mode}")


def _read_sheet_df(path: Path, sheet_name: str) -> pd.DataFrame:
    return pd.read_excel(
        path,
        sheet_name=sheet_name,
        header=None,
        engine=_engine_for_path(path),
        dtype=object,
    )


def _build_headers(
    df: pd.DataFrame,
    header_row: int,
    start_col_idx: int,
    end_col_idx: int,
) -> List[str]:
    row_idx = header_row - 1
    if row_idx >= len(df):
        raise ValueError(f"Header row out of bounds: row={header_row}")
    values = df.iloc[row_idx, start_col_idx : end_col_idx + 1].tolist()
    return [_header_cell_to_text(value) for value in values]


def _build_record(
    source_id: str,
    source_file: str,
    sheet_name: str,
    row_number: int,
    headers: Sequence[str],
    values: Sequence[Any],
) -> Dict[str, Any]:
    record: Dict[str, Any] = {
        META_FIELDS[0]: False,
        META_FIELDS[1]: source_id,
        META_FIELDS[2]: source_file,
        META_FIELDS[3]: sheet_name,
        META_FIELDS[4]: row_number,
    }
    for header, value in zip(headers, values):
        record[header] = value
    return record


def get_sheet_headers(
    source_file: str | Path,
    contract: SourceContract,
    sheet_name: str,
) -> List[List[str]]:
    path = Path(source_file)
    df = _read_sheet_df(path, sheet_name=sheet_name)
    start_col_idx = _col_to_index(contract.header_rule.start_col)
    end_col_idx = _col_to_index(contract.header_rule.end_col)
    headers_top = _build_headers(df, contract.header_rule.start_row, start_col_idx, end_col_idx)
    if not contract.split_dual_header_rows:
        return [headers_top]
    headers_bottom = _build_headers(df, contract.header_rule.end_row, start_col_idx, end_col_idx)
    return [headers_top, headers_bottom]


def read_records_from_file(source_file: str | Path, contract: SourceContract) -> List[SheetReadResult]:
    path = Path(source_file)
    with pd.ExcelFile(path, engine=_engine_for_path(path)) as xls:
        target_sheets = _select_target_sheets(xls.sheet_names, contract)
    start_col_idx = _col_to_index(contract.header_rule.start_col)
    end_col_idx = _col_to_index(contract.header_rule.end_col)

    results: List[SheetReadResult] = []
    for sheet_name in target_sheets:
        df = _read_sheet_df(path, sheet_name=sheet_name)
        original_headers_top = _build_headers(df, contract.header_rule.start_row, start_col_idx, end_col_idx)
        headers_top = _dedupe_headers(original_headers_top)

        original_headers_bottom: List[str] | None = None
        headers_bottom: List[str] | None = None
        if contract.split_dual_header_rows:
            original_headers_bottom = _build_headers(
                df,
                contract.header_rule.end_row,
                start_col_idx,
                end_col_idx,
            )
            headers_bottom = _dedupe_headers(original_headers_bottom)

        records: List[Dict[str, Any]] = []
        for row_idx in range(contract.resolved_data_start_row - 1, len(df)):
            row_values = df.iloc[row_idx, start_col_idx : end_col_idx + 1].tolist()
            if all(_is_empty_cell(value) for value in row_values):
                continue

            row_number = row_idx + 1
            records.append(
                _build_record(
                    source_id=contract.source_id,
                    source_file=str(path),
                    sheet_name=sheet_name,
                    row_number=row_number,
                    headers=headers_top,
                    values=row_values,
                )
            )
            if headers_bottom is not None:
                records.append(
                    _build_record(
                        source_id=contract.source_id,
                        source_file=str(path),
                        sheet_name=sheet_name,
                        row_number=row_number,
                        headers=headers_bottom,
                        values=row_values,
                    )
                )

        original_header_groups: List[List[str]] = [original_headers_top]
        header_groups: List[List[str]] = [headers_top]
        if headers_bottom is not None:
            original_header_groups.append(original_headers_bottom or [])
            header_groups.append(headers_bottom)

        results.append(
            SheetReadResult(
                sheet_name=sheet_name,
                records=records,
                original_headers=original_header_groups,
                headers=header_groups,
            )
        )
    return results
