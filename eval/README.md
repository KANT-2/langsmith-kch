# 평가 (데이터·도메인)

## 검색 비교 실험 (Advanced RAG: BM25 vs Dense vs Hybrid)

```bash
# 저장소 루트에서. 검색기(app.rag)와 코퍼스(data/sources)가 있는 상태에서
uv run --project backend python eval/experiments/hit_at_3.py --tag <꼬리표>
uv run --project backend python eval/experiments/hit_at_3.py --split dev --modes bm25,hybrid
```

- 같은 corpus · 같은 질문 · k=3 · 같은 필터(`applies_to` · `as_of`)로 세 방식을 돌린다
- 결과: `eval/results/hit_at_3_<split>_<꼬리표>.json`(문항별 반환·순위·실패 사례)과 `.md`(표)
- Dense를 못 쓰면(임베딩 키 없음) `미측정`과 사유를 적는다. hybrid가 bm25로 내려가 실행되면
  hybrid 수치로 쓰지 않고 `미측정`으로 적는다
- `LANGSMITH_API_KEY`가 있으면 데이터셋(`yaksokssi-retrieval-v1`)과 mode별 실험을 올린다

## 지표

| 지표 | 정의 |
|---|---|
| Hit@3 | 정답 조항이 코퍼스에 있는 문항 중, 상위 3개 안에 정답 조항(또는 그 항·호 청크)이 있는 비율 |
| MRR@3 | 첫 정답 순위의 역수 평균 (3위 밖이면 0) |
| 근거 없는 질문 오반환율 | `answerable=false` 문항에서 1건 이상 돌려준 비율 |
| 시행일 위반 행 | `as_of`에 효력이 없는 판본을 돌려준 행 수 |
| 정답 조항 코퍼스에 없음 | 정답 ID가 코퍼스에 하나도 없어 Hit 분모에서 뺀 문항 (코퍼스 보강 목록) |

## 문항 (`datasets/retrieval_questions.json`)

- 40문항: 선결제 18 · 차용 16 · 근거 없음 6. dev 27 / holdout 13 (family 단위 분리)
- 정답 ID는 코퍼스 계약 `<source_id>:art<조>[-p<항>][-i<호>]`. 조 단위 정답은 그 조의 항·호도 정답
- `<source_id>:`로 끝나는 정답은 조항 ID가 아직 없어 문서 단위로 맞춘다 (표준약관·분쟁해결기준·안내)
- 문항의 가정 source_id가 코퍼스와 다르면 `datasets/source_id_aliases.json`에 적는다
- holdout은 파라미터·임계값 조정에 쓰지 않는다
