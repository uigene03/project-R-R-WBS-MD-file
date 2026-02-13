from __future__ import annotations

import csv
import fnmatch
import unicodedata
from pathlib import Path

import pytest

from extract.contract import META_FIELDS, get_source_contract
from extract.readers import get_sheet_headers, read_records_from_file
from extract.run_extract import run_extract
from extract.validate import DuplicateKeyError, check_uniqueness_and_write_errors


DATA_ROOT = Path("data") / "재경자동화데이터"

SOURCE_CASES = [
    ("S01_매입전자계산서목록_xls", "매입전자계산서목록*.xls"),
    ("S02_매출전자세금계산서목록_xls", "매출전자*.xls"),
    ("S03_거래처등록_xlsx", "거래처등록.xlsx"),
    ("S04_청구명세서조회_xls", "청구명세서조회_24년.xls"),
    ("S05_기업은행_거래내역조회_주거래_xlsx", "기업은행 거래내역조회_주거래.xlsx"),
    ("S06_삼성생명_적립금입출금내역_xls", "삼성생명_적립금 입출금내역조회.xls"),
    ("S07_우리은행_거래내역조회_xlsx", "우리은행 거래내역조회_*.xlsx"),
    ("S08_한국투자증권_전체거래내역_xlsx", "한국투자증권 전체거래내역_*.xlsx"),
    ("S09_계정별원장_xls", "계정별원장_24.xls"),
]


def _find_sample_file(pattern: str) -> Path:
    pattern_nfc = unicodedata.normalize("NFC", pattern)
    for path in DATA_ROOT.rglob("*"):
        if not path.is_file():
            continue
        name_nfc = unicodedata.normalize("NFC", path.name)
        if fnmatch.fnmatch(name_nfc, pattern_nfc):
            return path
    pytest.skip(f"Sample file not found for pattern={pattern}")


@pytest.mark.parametrize(("source_id", "name_pattern"), SOURCE_CASES)
def test_extract_smoke_per_source(source_id: str, name_pattern: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sample_file = _find_sample_file(name_pattern)
    out_dir = tmp_path / "out"
    batch_id = "20260211_test"

    records_csv = run_extract(
        source_id=source_id,
        input_glob_pattern=str(sample_file),
        out_dir=str(out_dir),
        batch_id=batch_id,
    )

    assert records_csv.exists()

    with records_csv.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        headers = reader.fieldnames or []

    assert len(rows) > 0
    assert "parsing_failed_date" in headers
    assert rows[0]["parsing_failed_date"] in {"True", "False"}
    assert headers[: len(META_FIELDS)] == list(META_FIELDS)

    contract = get_source_contract(source_id)
    source_results = read_records_from_file(sample_file, contract=contract)
    expected_headers = get_sheet_headers(
        sample_file,
        contract=contract,
        sheet_name=source_results[0].sheet_name,
    )
    original_headers = source_results[0].original_headers

    for expected_group, original_group in zip(expected_headers, original_headers, strict=True):
        for header in expected_group:
            assert header in original_group

    captured = capsys.readouterr()
    assert "parsing_failed_date_rate=" in captured.out
    assert "uniqueness_check_result=" in captured.out


def test_uniqueness_duplicate_writes_errors_and_raises(tmp_path: Path) -> None:
    records = [
        {
            "parsing_failed_date": False,
            "source_id": "SXX",
            "source_file": "a.xls",
            "sheet_name": "Sheet1",
            "row_number": 10,
            "증빙번호": "A001",
        },
        {
            "parsing_failed_date": False,
            "source_id": "SXX",
            "source_file": "a.xls",
            "sheet_name": "Sheet1",
            "row_number": 11,
            "증빙번호": "A001",
        },
    ]
    errors_csv_path = tmp_path / "errors.csv"

    with pytest.raises(DuplicateKeyError):
        check_uniqueness_and_write_errors(
            records=records,
            uniqueness_key_candidates=(("증빙번호",),),
            errors_csv_path=errors_csv_path,
        )

    assert errors_csv_path.exists()
    with errors_csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert all(row["error_type"] == "duplicate_uniqueness_candidate_key" for row in rows)
