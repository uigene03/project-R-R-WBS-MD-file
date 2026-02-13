from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Tuple

import pandas as pd

from .contract import META_FIELDS


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if pd.isna(value):
        return True
    return False


def _trim_if_str(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip()
    return value


def _parse_number(value: Any) -> Any:
    if _is_blank(value):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value

    text = str(value).replace(",", "").strip()
    if text == "":
        return value
    try:
        number = Decimal(text)
    except InvalidOperation:
        return value

    if number == number.to_integral():
        return int(number)
    return float(number)


def _parse_date(value: Any) -> tuple[Any, bool]:
    if _is_blank(value):
        return value, True

    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, datetime.min.time())
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30", errors="raise").to_pydatetime()
        except Exception:
            return value, False
    else:
        parsed_ts = pd.to_datetime(value, errors="coerce")
        if pd.isna(parsed_ts):
            return value, False
        parsed = parsed_ts.to_pydatetime()

    if (
        parsed.hour == 0
        and parsed.minute == 0
        and parsed.second == 0
        and parsed.microsecond == 0
    ):
        return parsed.date().isoformat(), True
    return parsed.replace(microsecond=0).isoformat(sep=" "), True


def normalize_records(
    records: Iterable[Dict[str, Any]],
    date_candidates: Tuple[str, ...],
    number_candidates: Tuple[str, ...],
) -> tuple[List[Dict[str, Any]], int]:
    normalized: List[Dict[str, Any]] = []
    failed_date_count = 0
    date_candidate_set = set(date_candidates)
    number_candidate_set = set(number_candidates)

    for record in records:
        row = dict(record)
        row[META_FIELDS[0]] = False

        for key, value in list(row.items()):
            if key in META_FIELDS:
                continue
            value = _trim_if_str(value)

            if key in number_candidate_set:
                value = _parse_number(value)

            if key in date_candidate_set:
                converted, ok = _parse_date(value)
                if ok:
                    value = converted
                else:
                    row[META_FIELDS[0]] = True
            row[key] = value

        if row[META_FIELDS[0]]:
            failed_date_count += 1
        normalized.append(row)

    return normalized, failed_date_count

