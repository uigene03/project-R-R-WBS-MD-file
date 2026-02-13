# Gate Path Policy

- Human C: `configs/project.yaml`만 편집 가능.
- Human C: `business_semantics`는 enum/boolean/list만 사용(자유서술 금지).
- Human A: `configs/data_contract_checklist.md`에서 PASS/FAIL 체크만 수행.
- Human B: `finauto validate` 실행 + `outputs/evidence` 수집만 수행 가능.
- Human B: 코드(`src/`) 및 SQL(`sql/`) 변경 금지.
