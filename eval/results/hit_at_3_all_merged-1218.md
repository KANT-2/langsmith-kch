# 검색 비교 (k=3, split=all, 문항 40개)

- 데이터셋: `yaksokssi-retrieval-v1` v1
- 코퍼스 조항 수: 33
- 검색기: app.rag.tools.build_searcher(data/sources).search · dense_available=False (OPENAI_API_KEY 없음 — Dense 사용 불가, BM25만 동작)
- 실행: 2026-12-18T00:55:34+00:00

| mode | 상태 | Hit@3 | MRR@3 | 채점 문항 | 문서 단위만 | 근거 없는 질문 오반환율 | 시행일 위반 행 | 정답 조항 코퍼스에 없음 |
|---|---|---|---|---|---|---|---|---|
| bm25 | 측정 | 0.778 | 0.620 | 18 | 0 | 0.833 | 0 | 16 |
| dense | 미측정: DenseUnavailable: OPENAI_API_KEY 없음 — Dense 사용 불가, BM25만 동작 | | | | | | | |
| hybrid | 미측정: ModeFallback: hybrid 요청이 bm25로 실행됨: OPENAI_API_KEY 없음 — Dense 사용 불가, BM25만 동작 | | | | | | | |

## 나눠 보기 (Hit@3 / MRR@3)

| mode | dev | holdout | 선결제 | 차용 |
|---|---|---|---|---|
| bm25 | 0.786 / 0.619 | 0.750 / 0.625 | 1.000 / 0.857 | 0.636 / 0.470 |

## 실패 사례

### bm25 (9건)
- `RQ-L01` miss: 친구에게 돈을 빌려준 것도 법적으로 계약인가요? — 정답 ['civil_code:art598'] / 반환 ['interest_limit_act:art7', 'interest_limit_act:art2-p5', 'interest_limit_act:art2-p3']
- `RQ-L07` miss: 빌린 사람이 약속한 날보다 먼저 갚아도 되나요? — 정답 ['civil_code:art603'] / 반환 []
- `RQ-L09` miss: 돈을 늦게 갚으면 지연이자는 얼마로 계산하나요? — 정답 ['civil_code:art397', 'civil_code:art379'] / 반환 ['civil_code:art600', 'interest_limit_act:art3', 'interest_limit_act:art2-p2']
- `RQ-L14` miss: 빌려준 돈은 몇 년이 지나면 받을 권리가 없어지나요? — 정답 ['civil_code:art162'] / 반환 ['interest_limit_act:art4-p1', 'civil_code:art600', 'civil_code:art379']
- `RQ-N01` no_evidence_returned: A필라테스 연남점 원장님 개인 연락처를 알 수 있나요? — 정답 [] / 반환 ['door_to_door_act:art31', 'door_to_door_act:art32-p2', 'installment_act:art16-p2']
- `RQ-N02` no_evidence_returned: 카드 할부 환급을 받으면 연말정산 신용카드 소득공제가 바뀌나요? — 정답 [] / 반환 ['installment_decree:art11', 'door_to_door_act:art32-p3', 'installment_act:art2-i1']
- `RQ-N03` no_evidence_returned: 필라테스는 일주일에 몇 번 해야 효과가 있나요? — 정답 [] / 반환 ['door_to_door_act:art32-p2', 'door_to_door_act:art32-p4', 'door_to_door_act:art32-p3']
- `RQ-N04` no_evidence_returned: 친구에게 받은 이자도 종합소득세 신고를 해야 하나요? — 정답 [] / 반환 ['civil_code:art600', 'interest_limit_act:art4-p1', 'interest_limit_act:art2-p3']
- `RQ-N05` no_evidence_returned: 연락이 끊긴 친구의 새 주소를 알아내는 방법이 있나요? — 정답 [] / 반환 ['civil_code:art600', 'civil_code:art379', 'civil_code:art603-p2']

- LangSmith: skipped: LANGSMITH_API_KEY 없음
