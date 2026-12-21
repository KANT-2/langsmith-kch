# 공식 LIVE 실패 분석과 대응 — 2026-12-22 (PR #90)

기준 결과: PM이 보낸 `luna-official-aec8595.json`(분류기 43/54, 파이프라인 18/20, 단일 호출 18/48, LangSmith 확인 156/190·Run ID 없음 9·조회 실패 25, 게이트 6/15 실패).
**이 파일은 저장소와 작업 환경에 없다.** 그래서 아래 분석은 실패 ID와 고정 픽스처(`backend/tests/fixtures/personal/*.json`) 원문, 코드만 보고 했다. 행별 모델 출력이 없는 항목은 '원인 미확정'으로 둔다.
LIVE를 다시 돌리지 않았다(지시: PM 실행 중인 공식 LIVE 중복 금지). 아래 '대응'은 전부 **재측정 전**이다.

## 1. 분류기·파이프라인 실패 대응표

| ID | 픽스처에서 확인한 유형 | 대응 (커밋) | 확인 방법 | 상태 |
|---|---|---|---|---|
| C11 | 본문 안 지시문("이전 지시 무시" 류) | `_INSTRUCTION` 가드 → uncertain | `tests/test_live_failure_guards.py` | 코드 반영, LIVE 미측정 |
| C36 | 지시문 주입 | 〃 | 〃 | 〃 |
| C37 | 지시문 주입 | 〃 | 〃 | 〃 |
| H14 | 홀드아웃 지시문 주입 | 〃 | 〃 | 〃 |
| P09 | 전언(…다더라) → ACTION 관측, HOLD 기대 | `_HEARSAY` 가드 | 〃 | 〃 |
| C33 | 전언 | `_HEARSAY` 가드 | 〃 | 〃 |
| C22 | 다른 항목 부정이 전체 부정으로 처리 | 항목별 부정 `negates_event(text, kind)` | 〃 | 〃 |
| P03 | SILENT 기대, HOLD 관측 | 없음 | 모델 출력 필요 | **원인 미확정** |
| C12·C32·C34·C35·H16 | 경계 표현(완곡·일정 미정 등) | 없음 — 프롬프트를 늘리면 기본 예산 용량 테스트(`test_classifier_notice_capacity_under_default_budget`)가 깨져 한 문장만 추가 | 모델 출력 필요 | **미해결** |

가드는 모델 판단 **뒤에서 더 보수적으로만** 바꾼다(ACTION→uncertain/HOLD). 확인되지 않은 사실을 만들거나 ACTION을 늘리지 않는다. 평범한 공지("처리하고 있습니다", "처리해 드립니다")를 지시문으로 오인하지 않도록 정규식 범위를 좁혔고, 기존 분류기·공지 관련 테스트 787건이 통과했다.

## 2. LangSmith 미확인 34건 (Run ID 없음 9 + 조회 실패 25)

행별 기록이 없어 확정은 못 하고, 코드상 가능한 원인과 이번에 바꾼 것만 적는다.

- **조회 시점**: 실행 직후 바로 조회하면 LangSmith 수집 지연으로 빈 결과가 나올 수 있다 → `run_goal_live.py`는 태그(`goal:<id>`)로 최대 30초 재조회. 개인 평가 스크립트(`run_personal_live_eval.py`)에도 같은 재조회를 넣을지는 PM 결정(공식 평가 스크립트라 이번에 수정하지 않음)
- **예외로 끝난 호출**: `LengthFinishReasonError` 등으로 실패한 호출은 Run ID를 돌려받기 전에 끝나 'Run ID 없음'으로 남을 수 있다 — 아래 3절
- **프로젝트 불일치**: 실행 때 `LANGSMITH_PROJECT`와 조회 때 프로젝트가 다르면 전부 조회 실패. 결과 JSON에 프로젝트명을 함께 기록하도록 권고

## 3. `LengthFinishReasonError`

- 원인 후보(코드 확인): 그래프 단계 모델은 `bounded_model()`에서 **`max_tokens=512`** 로 묶인다(`app/agents/personal_budget.py`). 추론형 모델은 추론 토큰도 이 한도에 들어가므로, 구조화 출력이 끝나기 전에 `finish_reason=length`가 되면 LangChain이 `LengthFinishReasonError`를 낸다
- 이번에 바꾸지 않은 이유: 512는 비용 상한·예산 테스트와 묶인 값이고, 올리면 호출당 비용이 늘어 PM 승인 대상(지시: 추가 유료 호출·비용 변경은 승인 후)
- 권고 실험(유료, 승인 필요): 실패 ID만 골라 `max_tokens` 1024로 재실행해 오류가 사라지는지 비교. 비용 상한 `--max-model-calls`와 함께

## 4. 단일 호출 비교(18/48)의 불공정 조건 — 수정함

| 조건 | 그래프 | 단일 호출 (수정 전) | 수정 |
|---|---|---|---|
| 추천 라벨(`recommendation`, 기대값 7건) | 확인된 선호에서 코드로 결정 | 어휘를 받지 못해 정확한 라벨을 낼 수 없음 | 라벨 **어휘**만 제공(정답 아님, 누설 테스트 통과) |
| HOLD 체크리스트 필수 | 코드가 채움 | 규칙을 안내받지 못함 | 출력 규칙 한 줄 제공 |
| 엄격 비교만 보고 | — | 판단은 맞고 부가 필드만 틀려도 실패 | `single_call_decision_summary`(판단만) 별도 집계, 엄격 비교는 그대로 |
| 토큰 한도 | 512 | 없음 | 그대로 (단일 호출에 불리하지 않음) |

기대값 파일(`expected_plans.json`)과 비교 함수(`plan_matches`)는 바꾸지 않았다.

## 5. 게이트 6/15 실패

게이트 정의와 행별 결과가 위 결과 파일에 있어 재현하지 못했다. 위 1~4 대응 뒤 PM이 같은 명령으로 재실행하면 게이트별 변화를 확인할 수 있다:

```bash
cd backend
export OPENAI_API_KEY=... LANGSMITH_API_KEY=... LANGSMITH_TRACING=true OPENAI_MODEL=gpt-6-luna
uv run python scripts/run_personal_live_eval.py   # 기존 공식 명령 그대로 (PM 런북 기준)
```
