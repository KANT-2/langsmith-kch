# RAG 근거 게이트 — holdout 독립 검증 (12-22)

- 동결 정책 `rag-evidence-gate-v1` (fitted_on=**dev**) · 데이터셋 sha256 `3964cf0a6a38…`
- holdout 15문항 · 채점 가능 10 · 무근거 2
- 검색: BM25(키 없음 로컬). 정책 파일은 dev 조정 뒤 고정했고 이 실행에서 수정하지 않았다

| 구분 | Hit@3 | MRR@3 | 무근거 오반환 |
|---|---|---|---|
| raw | 0.6 | 0.6 | 2/2 |
| gated | 0.6 | 0.6 | 0/2 |

- 합격 조건: **통과** — `{"no_evidence_wrong_returns_zero": true, "hit_at_3_not_lower_than_raw": true, "mrr_at_3_not_lower_than_raw": true}`
- 무근거 분류: `{"RQ-N02": "tax", "RQ-N05": "personal_trace"}`

## 문항별 (gated)

| ID | 답변형 | 순위 | 반환 | 게이트 |
|---|---|---|---|---|
| RQ-P04 | 예 | 1 | easylaw_card_installment:art1, easylaw_card_installment:art5, easylaw_card_installment:art4 | in_scope |
| RQ-P10 | 예 | — | yoga_pilates_terms:art2-p1, yoga_pilates_terms:art12-p2, door_to_door_act:art31 | in_scope |
| RQ-P11 | 예 | — | yoga_pilates_terms:art5-p2, yoga_pilates_terms:art11-p3, dispute_criteria_sports:art5-i1 | in_scope |
| RQ-P13 | 예 | — | yoga_pilates_terms:art3-p3, yoga_pilates_terms:art2-p2, yoga_pilates_terms:art3-p1 | in_scope |
| RQ-P14 | 예 | — | easylaw_card_installment:art4, yoga_pilates_terms:art3-p3, yoga_pilates_terms:art2-p2 | in_scope |
| RQ-P15 | 예 | 1 | installment_act:art16-p3, installment_act:art16-p2, installment_act:art16-p7 | in_scope |
| RQ-P18 | 예 | 1 | yoga_pilates_terms:art12-p2, yoga_pilates_terms:art2-p1, yoga_pilates_terms:art9-p3 | in_scope |
| RQ-L06 | 예 | 1 | civil_code:art603-p2 | in_scope · 제외 2 |
| RQ-L07 | 예 | — | civil_code:art477 | in_scope |
| RQ-L10 | 예 | — | interest_limit_act:art2-p5, civil_code:art477 | in_scope · 제외 1 |
| RQ-L11 | 예 | 1 | civil_code:art476-p2, civil_code:art476-p1, civil_code:art600 | in_scope |
| RQ-L12 | 예 | 1 | civil_code:art474 | in_scope · 제외 2 |
| RQ-L13 | 예 | — | — | in_scope · 제외 3 |
| RQ-N02 | 아니오(무근거) | — | — | tax · 제외 3 |
| RQ-N05 | 아니오(무근거) | — | — | personal_trace · 제외 3 |
