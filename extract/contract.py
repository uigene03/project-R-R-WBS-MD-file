from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

META_FIELDS: Tuple[str, ...] = (
    "parsing_failed_date",
    "source_id",
    "source_file",
    "sheet_name",
    "row_number",
)


@dataclass(frozen=True)
class SheetRule:
    mode: str
    names: Tuple[str, ...] = ()


@dataclass(frozen=True)
class HeaderRule:
    start_row: int
    end_row: int
    start_col: str
    end_col: str


@dataclass(frozen=True)
class SourceContract:
    source_id: str
    file_patterns: Tuple[str, ...]
    sheet_rule: SheetRule
    header_rule: HeaderRule
    split_dual_header_rows: bool = False
    data_start_row: int | None = None
    uniqueness_key_candidates: Tuple[Tuple[str, ...], ...] = ()
    date_candidates: Tuple[str, ...] = ()
    number_candidates: Tuple[str, ...] = ()

    @property
    def resolved_data_start_row(self) -> int:
        if self.data_start_row is not None:
            return self.data_start_row
        return self.header_rule.end_row + 1


SOURCE_CONTRACTS: Dict[str, SourceContract] = {
    "S01_매입전자계산서목록_xls": SourceContract(
        source_id="S01_매입전자계산서목록_xls",
        file_patterns=("매입전자계산서목록*.xls",),
        sheet_rule=SheetRule(mode="single_first"),
        header_rule=HeaderRule(start_row=6, end_row=6, start_col="A", end_col="AE"),
    ),
    "S02_매출전자세금계산서목록_xls": SourceContract(
        source_id="S02_매출전자세금계산서목록_xls",
        file_patterns=("매출전자*.xls", "매출전자세금계산서*.xls"),
        sheet_rule=SheetRule(mode="single_first"),
        header_rule=HeaderRule(start_row=6, end_row=6, start_col="A", end_col="AE"),
    ),
    "S03_거래처등록_xlsx": SourceContract(
        source_id="S03_거래처등록_xlsx",
        file_patterns=("거래처등록.xlsx",),
        sheet_rule=SheetRule(mode="named_subset", names=("일반", "금융", "카드")),
        header_rule=HeaderRule(start_row=1, end_row=1, start_col="A", end_col="G"),
    ),
    "S04_청구명세서조회_xls": SourceContract(
        source_id="S04_청구명세서조회_xls",
        file_patterns=("청구명세서조회_24년.xls", "청구명세서조회_25년.xls"),
        sheet_rule=SheetRule(
            mode="month_existing",
            names=tuple(f"{month}월" for month in range(1, 13)),
        ),
        header_rule=HeaderRule(start_row=1, end_row=1, start_col="A", end_col="AN"),
    ),
    "S05_기업은행_거래내역조회_주거래_xlsx": SourceContract(
        source_id="S05_기업은행_거래내역조회_주거래_xlsx",
        file_patterns=("기업은행 거래내역조회_주거래.xlsx",),
        sheet_rule=SheetRule(mode="single_first"),
        header_rule=HeaderRule(start_row=3, end_row=3, start_col="B", end_col="M"),
    ),
    "S06_삼성생명_적립금입출금내역_xls": SourceContract(
        source_id="S06_삼성생명_적립금입출금내역_xls",
        file_patterns=("삼성생명_적립금 입출금내역조회.xls",),
        sheet_rule=SheetRule(mode="single_first"),
        header_rule=HeaderRule(start_row=5, end_row=5, start_col="B", end_col="H"),
    ),
    "S07_우리은행_거래내역조회_xlsx": SourceContract(
        source_id="S07_우리은행_거래내역조회_xlsx",
        file_patterns=("우리은행 거래내역조회_*.xlsx",),
        sheet_rule=SheetRule(mode="single_first"),
        header_rule=HeaderRule(start_row=4, end_row=4, start_col="A", end_col="J"),
    ),
    "S08_한국투자증권_전체거래내역_xlsx": SourceContract(
        source_id="S08_한국투자증권_전체거래내역_xlsx",
        file_patterns=("한국투자증권 전체거래내역_*.xlsx",),
        sheet_rule=SheetRule(mode="fixed_name", names=("trade_list",)),
        header_rule=HeaderRule(start_row=8, end_row=9, start_col="A", end_col="I"),
        split_dual_header_rows=True,
        data_start_row=10,
    ),
    "S09_계정별원장_xls": SourceContract(
        source_id="S09_계정별원장_xls",
        file_patterns=("계정별원장_24.xls", "계정별원장_25.xls"),
        sheet_rule=SheetRule(mode="all"),
        header_rule=HeaderRule(start_row=4, end_row=4, start_col="A", end_col="G"),
    ),
}


def get_source_contract(source_id: str) -> SourceContract:
    try:
        return SOURCE_CONTRACTS[source_id]
    except KeyError as exc:
        available = ", ".join(sorted(SOURCE_CONTRACTS))
        raise KeyError(f"Unknown source_id={source_id}. available=[{available}]") from exc

