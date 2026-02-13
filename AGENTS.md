# AGENTS.md — 재경자동화 프로젝트 (W-EXT-01 로컬 Codex 실행용)

## 목적
이 폴더에서 Codex CLI가 **재경 데이터 원천 엑셀/엑셀유사 파일을 Extract Spec v1대로 읽어** 표준 레코드로 출력하는 Worker 코드(W-EXT-01)를 생성/수정하도록 안내한다.

## Codex 동작 전제
- Codex는 실행 시 `AGENTS.md`를 탐색/읽고, 해당 지침을 우선 반영한다.
- 따라서 **Codex는 반드시 이 폴더(AGENTS.md가 있는 루트)에서 실행**한다.

## 절대 규칙 (반드시 준수)
- **Extract Spec v1에 있는 헤더/시트/컬럼 원문/범위 규칙만 구현**한다. 임의 추론/추천/구조 변경 금지.
- 출력 컬럼명은 기본적으로 **원문 그대로** 유지한다.
  - (중복 헤더) 동일한 컬럼명이 한 시트 헤더에 2회 이상 존재하여 dict key 충돌이 발생하는 경우,
    - 원문 헤더는 `original_headers`(원문 리스트)로 100% 보존한다.
    - records.csv 출력용 key는 두 번째부터 `__2`, `__3` suffix를 붙여 **유일화**한다. (예: `상호`, `상호__2`)
    - 이 유일화는 “데이터 손실 없이 추출을 가능하게 하는 기술적 조치”로 간주한다.
  - (빈 헤더) 빈 문자열을 그대로 키로 유지할 수 있으면 유지한다.
    - 구현상 불가능하면 해당 소스를 “명세 충돌/불가”로 보고하고 오류로 종료한다.

- 모든 레코드에 공통 메타 5필드를 포함한다:
  - `parsing_failed_date` (bool)
  - `source_id` (str)
  - `source_file` (str)
  - `sheet_name` (str)
  - `row_number` (int, 엑셀 실제 행 번호)
- **유일성 후보 키**는 “추천”이 아니라 “검사 대상”이다.
  - 배치 내 중복 발견 시 `errors.csv`를 기록하고 비정상 종료(raise)한다.
- S08(한국투자증권 2행 헤더) 특수 규칙:
  - **2행 헤더 병합/평탄화 금지**
  - 8행/9행 헤더를 각각 별도의 스키마로 취급하여,
  - 데이터 1행을 **레코드 2개로 분해**해 저장한다(8행 기준 레코드 1개 + 9행 기준 레코드 1개)

## 폴더 구성(권장)
이 폴더에서 Codex를 실행한다.
- `AGENTS.md` (이 파일)
- `data/` : 재경 데이터 파일 저장
- `extract/` : Worker 코드(모듈)
- `out/` : 결과 출력
- `tests/` : 최소 단위 테스트

데이터가 현재 루트에 이미 있어도 괜찮다. 단, 코드는 `--input-glob`로 입력 경로를 받도록 구현한다.

## 데이터 파일(입력: data/에 배치)
아래 파일명 패턴을 `data/`에 둔다.
- `매입전자계산서목록*.xls`
- `매출전자*.xls` / `매출전자세금계산서*.xls`
- `거래처등록.xlsx`
- `청구명세서조회_24년.xls`, `청구명세서조회_25년.xls`
- `기업은행 거래내역조회_주거래.xlsx`
- `삼성생명_적립금 입출금내역조회.xls`
- `우리은행 거래내역조회_*.xlsx`
- `한국투자증권 전체거래내역_*.xlsx`
- `계정별원장_24.xls`, `계정별원장_25.xls`

## Extract Spec v1 — Source별 “헤더/시트” 규칙(하드코딩 대상)
Source별 헤더/시트 규칙을 아래대로 “정확히” 하드코딩한다.

- S01_매입전자계산서목록_xls
  - 파일: `매입전자계산서목록*.xls`
  - 시트: 1개 고정
  - 헤더: 6행 A~AE (단일 헤더)
- S02_매출전자세금계산서목록_xls
  - 파일: `매출전자*` 또는 `매출전자세금계산서*`
  - 시트: 1개 고정
  - 헤더: 6행 A~AE (단일 헤더)
- S03_거래처등록_xlsx
  - 파일: `거래처등록.xlsx`
  - 시트: `일반`, `금융`, `카드` 반복
  - 헤더: 1행 A~G (단일 헤더)
- S04_청구명세서조회_xls
  - 파일: `청구명세서조회_24년.xls`, `청구명세서조회_25년.xls`
  - 시트: `1월`~`12월` 반복(파일에 존재하는 시트만)
  - 헤더: 1행 A~AN (단일 헤더)
- S05_기업은행_거래내역조회_주거래_xlsx
  - 파일: `기업은행 거래내역조회_주거래.xlsx`
  - 시트: 1개 고정
  - 헤더: 3행 B~M (단일 헤더)
- S06_삼성생명_적립금입출금내역_xls
  - 파일: `삼성생명_적립금 입출금내역조회.xls`
  - 시트: 1개 고정
  - 헤더: 5행 B~H (단일 헤더)
- S07_우리은행_거래내역조회_xlsx
  - 파일: `우리은행 거래내역조회_*.xlsx`
  - 시트: 1개 고정
  - 헤더: 4행 A~J (단일 헤더)
- S08_한국투자증권_전체거래내역_xlsx
  - 파일: `한국투자증권 전체거래내역_*.xlsx`
  - 시트: `trade_list` 고정
  - 헤더: 8~9행 A~I (2행 헤더)
  - 데이터행 1개 → 레코드 2개 분해 저장
- S09_계정별원장_xls
  - 파일: `계정별원장_24.xls`, `계정별원장_25.xls`
  - 시트: 모든 시트 반복(시트명=계정과목)
  - 헤더: 4행 A~G (단일 헤더)

## 구현 언어/의존성
- Python 3.11+ 권장
- 필수 패키지:
  - pandas
  - openpyxl (xlsx)
  - xlrd (xls)
  - pyarrow (parquet 출력 시)
  - pytest (테스트)

필요 시 Codex가 `requirements.txt`를 생성하고 위 패키지를 포함시킨다.

## Worker가 생성해야 하는 파일(최소)
- `extract/contract.py` : Source 설정(헤더/시트/범위/유일키/타입후보)
- `extract/readers.py` : xls/xlsx 읽기 + 시트 반복 + 헤더 파싱
- `extract/normalize.py` : 값 정규화(문자 trim, 숫자/날짜 후보 변환 시도)
- `extract/validate.py` : `parsing_failed_date` 계산 + 유일키 배치중복 체크
- `extract/run_extract.py` : CLI 엔트리포인트
- `tests/test_extract_smoke.py` : 최소 스모크 테스트

## 공통 레코드 규격
모든 데이터행은:
1) 메타 5필드
2) 그 뒤에 “원문 컬럼명” key/value

로 저장한다.
3) (중복 헤더 발생 시) records.csv의 컬럼명은 유일화된 헤더를 사용하며, 원문 헤더 리스트는 `original_headers`로 별도 보존된다.

## 타입 파싱 규칙(후보 기반)
- date 후보 컬럼만 날짜 파싱을 “시도”한다.
  - 파싱 실패 시 해당 행 `parsing_failed_date=True`
  - 실패해도 행은 출력(원문은 유지하거나, 변환 컬럼을 따로 만들지 말고 값이 None이 되더라도 원문을 손실하지 않는 방식 택1)
- number 후보 컬럼은 숫자 변환 가능할 때만 변환(불가하면 원문 유지 또는 None)

## 유일성 후보키(배치 내 중복 0건 검사)
- Extract Spec v1의 유일성 후보키 조합을 그대로 검사한다.
- 배치 내 중복 발견 시:
  - `errors.csv`에 key값/행정보(파일,시트,row_number)/원본행을 기록
  - 프로세스는 예외로 종료

## 출력 규격
- `out/<source_id>/<batch_id>/records.csv` (기본)
- `out/<source_id>/<batch_id>/errors.csv` (중복/파싱 관련 오류)
- 표준출력 로그에 아래를 반드시 출력:
  - source_id, file, sheet, row_count, parsing_failed_date_rate, uniqueness_check_result

## CLI 실행 예시
- 우리은행(S07):
  - `python -m extract.run_extract --source-id S07_우리은행_거래내역조회_xlsx --input-glob "data/우리은행 거래내역조회_*.xlsx" --out-dir out --batch-id 20260211_01`
- 계정별원장(S09):
  - `python -m extract.run_extract --source-id S09_계정별원장_xls --input-glob "data/계정별원장_*.xls" --out-dir out --batch-id 20260211_01`

## 최소 테스트(반드시 통과)
- `pytest -q`
- 각 Source ID별로 샘플 파일 1개를 돌려서:
  1) rows > 0
  2) 원문 헤더(`original_headers`)에 계약 헤더가 포함되는지 확인하며, 중복 헤더가 있는 경우 records.csv는 유일화된 컬럼명(`__2`, `__3` 등)을 사용할 수 있다.

  3) `parsing_failed_date`가 bool이며 비율을 로그로 출력
  4) 유일키 중복 검출 단위테스트 1개(의도적으로 복제행 삽입)

## Codex CLI 설치/실행 (참고)
- 설치: `npm install -g @openai/codex` 또는 `brew install --cask codex`
- 실행: 이 폴더에서 `codex`
