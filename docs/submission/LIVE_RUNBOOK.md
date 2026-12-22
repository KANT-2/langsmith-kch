# LIVE 실행 안내 (실모델 + LangSmith)

키가 있는 사람이 로컬에서 한 번 돌리면 실제 Run ID를 얻을 수 있어요. 키는 채팅·GitHub·문서에 적지 않아요.
아래 명령은 통합 RC 브랜치 `integ/v15-rc`(PR #58) 기준이에요. **아직 아무도 실행하지 않았어요.**

## 1. 필요한 환경변수

`backend/.env`(커밋 금지) 또는 터미널에만 넣어요.

| 변수 | 값 | 용도 |
|---|---|---|
| `OPENAI_API_KEY` | 본인 키 | 공지 분류·요청서 작성·Personal 판단·Deep Agents 교차 검토 |
| `OPENAI_MODEL` | `gpt-6-luna` (기본값, 학원 API 허용 모델) | gpt-4o-mini는 권한 오류 |
| `LANGSMITH_API_KEY` | 본인 키 | 추적 |
| `LANGSMITH_TRACING` | `true` | 추적 켜기 |
| `LANGSMITH_PROJECT` | 예: `ttedon-live-1221` | Run ID를 모을 프로젝트 |
| `DEEP_AGENT_NOTICE_REVIEW` | `true` (기본값) | 폐업 공지 흐름의 Deep Agents 교차 검토 |

`OPENAI_EMBEDDING_MODEL`을 넣으면 Dense 검색도 켜져요. 비우면 BM25만 써요.

## 2. 대표 장면 5개와 실제 장면 ID

| LIVE 장면 | 실행하는 장면 | 확인할 것 |
|---|---|---|
| 1. 운영 종료 공지 → RAG 근거 → 요청서 | S1, DA | ACTION, 요청서 2건, 원문 확인된 인용, Deep Agents 위임·도구 호출 |
| 2. 근거 부족·소문 → HOLD | S3 | 요청서 0건, HOLD |
| 3. 사용자 상태·선호에 따른 개인화 | S4, S9 | A 카드사+센터 / B 센터만 / D SILENT, 알림 켬·끔에 따라 ACTION·SILENT |
| 4. 차용 기한 이벤트 → 능동 판단 | S9 | D-3 ACTION(문구 준비), 끈 약속 D0 SILENT |
| 5. 정정 공지 → 이전 행동 무효화 | S5 (+ S8 환불 확인) | 옛 요청서 승인 409, 모의 발송 0건 |

## 3. 실행 순서

PowerShell (Windows):

```powershell
cd backend
uv sync
$env:OPENAI_API_KEY="..."; $env:LANGSMITH_API_KEY="..."
$env:LANGSMITH_TRACING="true"; $env:LANGSMITH_PROJECT="ttedon-live-1221"
$env:PYTHONUTF8="1"
$start = (Get-Date).ToString("yyyy-MM-ddTHH:mm:sszzz")
# ① 비용 없이 환경만 확인 (Personal 평가 dry-run)
uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --representative --dry-run --max-cost-usd 5
# ② 심사 장면 전체를 실모델로 (장면 10개, 공지마다 모델 호출 여러 번)
uv run python -m scripts.submission_scenarios --out ../docs/submission/runs
# ③ 실제로 남은 Run ID만 기록
uv run python -m scripts.list_langsmith_runs --since $start --out ../docs/traces
```

bash (macOS·Linux):

```sh
cd backend && uv sync
export OPENAI_API_KEY=... LANGSMITH_API_KEY=... LANGSMITH_TRACING=true LANGSMITH_PROJECT=ttedon-live-1221 PYTHONUTF8=1
start=$(date +%Y-%m-%dT%H:%M:%S%:z)
uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --representative --dry-run --max-cost-usd 5
uv run python -m scripts.submission_scenarios --out ../docs/submission/runs
uv run python -m scripts.list_langsmith_runs --since "$start" --out ../docs/traces
```

선택: Personal 대표 5건 실모델 평가 `uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --representative --trace --max-cost-usd 5 --out ../docs/traces/personal-live.json`

## 4. 비용

- 모델은 `gpt-6-luna`(가격 미확인 → `--price-per-mtok 입력,출력`을 학원 안내 단가로 넣어야 시작), Personal 평가는 `--max-cost-usd 5` 상한이 있어요.
- 심사 장면 스크립트에는 비용 상한이 없어요. 공지 1건에 분류 1번, Personal 1번, 요청서 경로별 1~2번, Deep Agents 7~10번 정도 모델을 불러요. 이 숫자는 코드 구조로 셈한 값이고 실측이 아니에요.
- Deep Agents 비용을 빼고 싶으면 `DEEP_AGENT_NOTICE_REVIEW=false`로 돌리면 돼요. 그러면 DA 장면은 not_run이에요.

## 5. 결과를 적는 규칙

- `docs/traces/`에는 ③이 LangSmith API에서 받아 적은 Run ID만 둬요. 손으로 쓰거나 추정한 ID는 넣지 않아요.
- 장면 실행 기록(`docs/submission/runs/scenarios-<sha>.md`)의 `mode`가 `real_model`인지 확인해요. `rule`이면 키가 안 들어간 거예요.
- 실모델에서 장면이 실패하면 실패 그대로 남겨요. 통과로 바꾸지 않아요.
- 실제 외부 발송은 없어요. 승인해도 모의 발송함(outbox)에만 쌓여요.
