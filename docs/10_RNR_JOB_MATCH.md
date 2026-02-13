# 10_RNR_JOB_MATCH

## 1. 휴먼 역할

양청우 책임
- Schedule PM
- 일정/마일스톤/승인 게이트 운영

정제헌 매니저
- DB Worker
- DDL/SQL/검증/성능

조의진 매니저
- Logic Worker
- 파이프라인/설정/JSON 리포트 생성

---

## 2. Planner Agents

Planner Agent
- 전체 설계 승인
- 최종 merge 승인권

Definition Agent
- 리포트 정의 고정
- payload 키 고정

Data Contract Agent
- 테이블 필드/타입/계약 정의

Validation Agent
- 검증 SQL 정의

Release Manager Agent
- 릴리즈 게이트 운영

---

## 3. Architect Agents

Architecture Agent
- 스키마 구조 검토

DB Performance Agent
- 인덱스/성능 검토

Security Agent
- 접근권한/환경변수 정책

Toolchain Agent
- 실행 표준 검토

---

## 4. Worker Agents

Ingestion Agent → 조의진
Raw Transform Agent → 조의진
Mapping Agent → 조의진
SSOT Builder Agent → 정제헌
Report Generator Agent → 조의진
QA & Benchmark Agent → 정제헌

---

## 5. 승인 구조

작업 흐름:

Planner → Worker (Task Spec)
Worker → Planner (Evidence + Repro + Validation)
Planner 승인 후 완료

Architect는 설계 제안만 가능.
최종 결정권은 Planner.
