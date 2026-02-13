# 00_PROJECT_OVERVIEW

## 1. 프로젝트 목적
재경 데이터(Source)를 수집 → 정제(Raw) → 표준화(SSOT) → 기간별 리포트(Daily/Weekly/Monthly/Quarterly/Yearly)로 생성한다.

원칙:
- Daily가 유일한 원본 리포트
- 월/분기/연은 Daily 합산 기반 스냅샷
- View 사용하지 않음
- .env는 프로젝트 외부 경로 사용

---

## 2. 전체 아키텍처 흐름

data/source
    ↓
src.ingestion_batch / src.source_object (원본 jsonb 보관)
    ↓
raw.* (핵심 컬럼 + raw_extra jsonb)
    ↓
ssot.* (표준 fact 테이블)
    ↓
rpt.daily_report
    ↓
rpt.weekly_report
rpt.monthly_report
rpt.quarterly_report
rpt.yearly_report

---

## 3. 패키지 구조

finance_auto/
  configs/
  data/
  db/
    ddl/
    checks/
  core/
  pipelines/
  tests/
  docs/

---

## 4. 환경변수 규칙

- .env는 프로젝트 내부에 두지 않는다.
- 위치: ~/.finance_auto/.env
- 없으면 실행 중단

---

## 5. 실행 순서

1. python -m pipelines.ingest_source
2. python -m pipelines.build_raw
3. python -m pipelines.build_ssot
4. python -m pipelines.build_reports
5. db/checks/*.sql 실행

---

## 6. 완료 기준 (Definition of Done)

- raw rowcount = source rowcount
- ssot 전표 차변=대변
- monthly = daily 합
- quarterly = daily 합
- yearly = daily 합
- 모든 check SQL PASS
