# finance_auto

간결 원칙 기반 재경 자동화 패키지입니다.

## Core Structure
- `pipelines/ingest_source.py`: source files -> `src.*`
- `pipelines/build_raw.py`: `src.*` -> `raw.*`
- `pipelines/build_ssot.py`: `raw.* + ref.*` -> `ssot.*`
- `pipelines/build_reports.py`: `ssot.*` -> `rpt.*`

## Configuration
- `configs/sources.yml`: source file read rules
- `configs/mappings.yml`: counterparty/account mapping rules
- `configs/definitions.yml`: report definitions and thresholds

## Database
- `db/ddl/*.sql`: schema/table DDL (`src`, `raw`, `ref`, `ssot`, `rpt`)
- `db/checks/*.sql`: rowcount, mapping coverage, journal balance, report reconciliation checks

## Data Folder
- `data/source/`: input files
- `data/archive/`: processed files archive

## Quick Start
```bash
python -m pipelines.ingest_source --source-id T01_sample_csv --batch-id BATCH_001 --source-dir data/source --dsn "$DATABASE_URL"
python -m pipelines.build_raw --source-id T01_sample_csv --batch-id BATCH_001 --dsn "$DATABASE_URL"
python -m pipelines.build_ssot --source-id T01_sample_csv --batch-id BATCH_001 --dsn "$DATABASE_URL"
python -m pipelines.build_reports --batch-id BATCH_001 --dsn "$DATABASE_URL"
```

## Test
```bash
pytest -q
```
