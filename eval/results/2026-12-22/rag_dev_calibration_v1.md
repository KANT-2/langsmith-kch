# RAG 근거 게이트 임계값 조정 — dev 분할 (12-22)

- 데이터셋: `yaksokssi-retrieval-v1` · sha256 `3964cf0a6a38…`
- dev 25문항만 조정 · holdout 15문항은 채점하지 않음
- 검색: BM25 (키 없이 로컬). Dense·Hybrid는 기존 5종 실측 결과를 그대로 쓴다(재측정 안 함)

| 정책 | Hit@3 | MRR@3 | 무근거 오반환 | 오반환 문항 | 답변형 통과행 0 |
|---|---|---|---|---|---|
| raw (게이트 없음) | 0.7 | 0.5167 | 3/4 | RQ-N01, RQ-N03, RQ-N04 | — |
| rag-evidence-gate-v1 | 0.7 | 0.5167 | 0/4 | — | 0 |

## 동결 후보 정책

```json
{
  "version": "rag-evidence-gate-v1",
  "min_bm25_score": 2.0,
  "min_dense_score": 0.3,
  "min_rrf_score": 0.0,
  "min_query_coverage": 0.2,
  "min_matched_terms": 1,
  "check_scope": true
}
```

- dev 합격 조건: **통과** (무근거 오반환 0, Hit@3·MRR@3 비하락, 답변형 통과행 0건 없음)
- 격자 108개 중 합격 45개. 가장 느슨한 합격 조합: `{'min_bm25_score': 0.0, 'min_query_coverage': 0.0, 'min_matched_terms': 0, 'no_evidence_wrong_returns': 0, 'hit@3': 0.7, 'mrr@3': 0.5167, 'scored_without_any_gated_row': [], 'dev_pass': True}`
- 지연 p50 3.81ms · p95 7.81ms (게이트 포함)

한계: dev 25문항(무근거 4문항)은 작다. 무근거 0건은 범위 분류 4개가 dev 무근거 문항을 모두
잡았다는 뜻이며 일반화 성능이 아니다. holdout은 동결 정책으로만 따로 검증한다.
