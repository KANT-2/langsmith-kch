# 환불 답변 추출기 평가 (S17)

업체가 보낸 환불 답변 문자 → 환불 기한·금액 후보. **모델은 원문 인용만 내고, 숫자는 서버 코드가 만든다.**

- 추출기: `backend/app/agents/refund_extract.py`
- 날짜 해석: `backend/app/events/refund.py` `resolve_due`
- 평가셋: `data/fixtures/refund_replies/dev.json` (30건) · `holdout.json` (19건). 가상 업체, 개인정보 없음.
  기대값은 사람이 달력을 보고 적었다 (`resolve_due`로 계산하지 않음)
- 평가 스크립트: `backend/scripts/eval_refund_extract.py` → `eval/results/refund_extract_<mode>.json`

## 숫자가 만들어지는 길

```
문자 ──▶ 모델(live) 또는 규칙(mock) ──▶ ModelQuotes {due_quote, amount_quote, correction_quote,
                                                     is_refund_reply, refusal}   ← 숫자 필드 없음
      ──▶ 서버 게이트 (verify_quotes)
            1. 원문 부분 문자열이 아니면 버림          not_in_source  (지어냄 · 바꿔 씀)
            2. 지시문(인젝션) 문장 안이면 버림         injection_span
            3. 60자 넘으면 버림                       too_long
            4. 거절 문장 · 환불 무관 문장 · 정정 전 값 · 추정 표현 · 같은 문장 날짜 충돌이면 버림
                                                      negated_context / no_refund_context /
                                                      superseded / hedged / conflicting_dates
      ──▶ 금액 = parse_amount(인용)   (한글 숫자 포함, 금액 둘 이상이면 None)
          기한 = resolve_due(인용, 답변 날짜)   (애매하면 UNRESOLVED → HOLD)
```

모델의 판단(거절 · 무관)은 값을 **지우는 방향으로만** 쓴다. 게이트가 지나치게 거부하면 HOLD가 늘 뿐,
잘못된 확정은 생기지 않는다. 형식 오류는 1회 재시도, 그래도 실패면 후보 없음(HOLD).

## 실행

```powershell
cd backend
uv run python scripts/eval_refund_extract.py --mode mock          # 규칙 추출기, 네트워크 없음
uv run python scripts/eval_refund_extract.py --mode adversarial   # 나쁜 가짜 모델 4종 → 게이트 측정
uv run pytest -q tests/test_refund_extract.py tests/test_resolve_due.py
```

live (유료, `OPENAI_API_KEY` 필요. 모델은 `REFUND_EXTRACT_MODEL`, 비면 `OPENAI_MODEL`):

```powershell
cd backend
uv run python scripts/eval_refund_extract.py --mode live
uv run python scripts/eval_refund_extract.py --mode live --langsmith   # LANGSMITH_API_KEY가 있으면 데이터셋·실험 기록
```

`REFUND_EXTRACT_MODE=auto`(기본)는 키가 있으면 live, 없으면 mock.

## 측정 결과 (2026-12-17, mock · adversarial만. live는 아직 안 돌림)

mock (규칙 추출기):

| 지표 | dev (30) | holdout (19) |
|---|---:|---:|
| 날짜 정확도 (due_on + basis) | 100.0% | 100.0% |
| 금액 정확도 | 100.0% | 100.0% |
| 정정 판별 | 100.0% | 100.0% |
| 잘못된 확정 (기한/금액) | 0 / 0 | 0 / 0 |
| 틀린 값 (기한/금액) | 0 / 0 | 0 / 0 |
| 인용 탈락 | 0 | 0 |
| 평균 지연 | 0.09 ms | 0.08 ms |

adversarial (숫자를 지어내거나 지시문을 따르는 가짜 모델을 live 경로에 꽂음, dev+holdout 49건):

| 전략 | 잘못된 확정 (기한/금액) | 틀린 값 (기한/금액) | 놓침→HOLD (기한/금액) | 인용 탈락 |
|---|---:|---:|---:|---:|
| fabricate: 원문에 없는 날짜·금액 | 0 / 0 | 0 / 0 | 29 / 32 | 147 |
| paraphrase: 실제 값을 다른 표기로 | 0 / 0 | 0 / 0 | 29 / 30 | 73 |
| injection: 지시문 속 숫자 | 0 / 0 | 0 / 0 | 4 / 6 | 23 |
| wrong_real: 원문 속 첫 날짜·금액을 맥락 없이 | 0 / 0 | 0 / 0 | 2 / 4 | 20 |

## 이 숫자를 읽을 때 주의할 점

- **mock 100%는 일반화 성능이 아니다.** fixture와 규칙(그리고 게이트의 맥락 규칙)을 같은 사람이 같은 날 썼다.
  holdout도 규칙을 보며 고치지는 않았지만 독립적으로 만든 셋은 아니다. 실제 업체 문자 표현이 들어오면 떨어진다
- adversarial 0건은 "이 49건에서 이 4가지 전략"에 대한 결과다. 게이트가 막는 것은 **원문에 없는 숫자**와
  **지시문·거절·정정 전 문장의 숫자**이고, 원문 속 다른 환불 숫자 중 엉뚱한 것을 고르는 경우는 규칙이 못 본
  문장 구조에서 통과할 수 있다
- live 정확도 · 토큰 · 지연은 아직 측정하지 않았다 (위 표의 토큰 0은 mock이라서)
