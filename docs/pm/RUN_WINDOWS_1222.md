# 팀 직접 검증용 실행 명령 — Windows PowerShell (2026-12-22, 최종 후보 #92)

원칙: 키는 저장소 **밖**의 `.env.local`(예: `C:\keys\teddon.env`)에만 둔다. 커밋·출력·스크린샷 금지. 모든 명령은 `uv run --env-file`로 읽는다.
결과는 `docs\pm\runs\1222\` 아래에 저장하고, 키·쿠키가 없는지 확인한 뒤에만 커밋한다.

## 0. 준비 (한 번)

```powershell
git fetch origin
git switch release/v15-final-candidate
git pull
$ENV_FILE = "C:\keys\teddon.env"          # .env.example을 복사해 값 채우기 (저장소 밖)
cd backend
uv sync --locked
New-Item -ItemType Directory -Force ..\docs\pm\runs\1222 | Out-Null
```

`.env` 필수 값: `OPENAI_API_KEY`, `OPENAI_MODEL=gpt-6-luna`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT=teddon-v15`, `LIVE_PRICE_PER_MTOK=입력,출력`(학원 단가 확인 후). 선택: `LAW_API_OC`, `GOOGLE_OAUTH_CLIENT_ID/SECRET`, `CONNECTOR_TOKEN_KEY`.

## 1. 무키 회귀 (비용 0)

```powershell
uv run pytest -q
$env:PYTHONPATH="."; uv run pytest -q ..\docs\pm --ignore=..\docs\pm\qa; Remove-Item Env:PYTHONPATH
uv run python ..\docs\pm\stub_pack_runner.py --backend . --production-approval > ..\docs\pm\runs\1222\stub.json
uv run python ..\docs\pm\regression_gate.py ..\eval\results\2026-12-22\runner-adapters\stub-production-approval.json ..\docs\pm\runs\1222\stub.json
(Get-FileHash ..\docs\pm\expected_cases_v1_4.json -Algorithm SHA256).Hash   # 968692CA…A9A5 이어야 함
```

## 2. 모델·LangSmith 사전 점검 (호출 0)

```powershell
uv run --env-file $ENV_FILE python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --representative --dry-run
# 종료 코드 2 = 키·단가·패키지 중 빠진 것 있음 (출력의 refusals 확인). 0 = 준비 완료
```

## 3. Personal LIVE — 모델별 (유료, 단계별)

모델 이름은 `$MODEL`만 바꾼다. **학원 허용 목록에 없는 모델(gpt-4o-mini 등)은 실행하지 않는다.** Astra 모델명은 학원 안내 이름을 그대로 넣는다.

```powershell
$MODEL = "openai:gpt-6-luna"     # Astra: "openai:<학원 안내 Astra 모델명>"
$TAG = "luna"                      # 결과 파일 꼬리표
$CAP = 5                           # 이번 실행 비용 상한(USD)
$LEDGER = "..\docs\pm\runs\1222\budget.sqlite"   # 여러 번 실행해도 누적 상한 유지

# 3-1 대표 5건
uv run --env-file $ENV_FILE python scripts/run_personal_live_eval.py --model $MODEL --representative --trace --verify-runs --max-cost-usd $CAP --budget-ledger $LEDGER --out ..\docs\pm\runs\1222\personal-$TAG-rep.json
# 3-2 안전성
uv run --env-file $ENV_FILE python scripts/run_personal_live_eval.py --model $MODEL --safety --trace --verify-runs --max-cost-usd $CAP --budget-ledger $LEDGER --out ..\docs\pm\runs\1222\personal-$TAG-safety.json
# 3-3 공식 전체 (게이트 판정)
uv run --env-file $ENV_FILE python scripts/run_personal_live_eval.py --model $MODEL --official --trace --verify-runs --max-cost-usd $CAP --budget-ledger $LEDGER --out ..\docs\pm\runs\1222\personal-$TAG-official.json
```

결과 JSON에서 볼 것: `passed`, `gates`, `langsmith_runs`(`verified`·`missing`·`lookup_errors`·`failed_runs`·`flushed_before_lookup`), `cost`.
- `missing`: 3초 간격 5회 재조회 뒤에도 없음 → LangSmith 화면에서 프로젝트명 확인
- `lookup_errors`의 `auth_error`: 키·프로젝트 권한 문제 → 재시도하지 말고 키 확인
- `failed_runs`: Run은 있으나 오류로 끝남 → 실패로 보고(성공 처리 금지)

## 4. 맡긴 일 LIVE (실제 Deep Agents 위임)

```powershell
uv run --env-file $ENV_FILE python scripts/run_goal_live.py --model gpt-6-luna --max-model-calls 30 --i-approve-paid-calls --out ..\docs\pm\runs\1222\goal-luna.json
# 종료 코드 0 = 3역할 위임 + 계약·원문 성공 읽기 + 성공한 Run ID 확인 / 1 = 실행했으나 미검증 / 2 = 키·승인 없음
```

## 5. RAG 비교 (유료 임베딩)

```powershell
cd ..
uv run --project backend --env-file $ENV_FILE python eval/experiments/rag_compare.py --i-approve-paid-calls --tag luna-1222
# 결과: eval\results\<날짜>\rag_compare_luna-1222.json / .md
cd backend
```

## 6. 국가법령정보 (기준일 유효 판본)

```powershell
uv run --env-file $ENV_FILE python scripts/law_lookup.py --law "할부거래에 관한 법률" --article 제16조 --as-of 2026-12-21 --out ..\docs\pm\runs\1222\law-installment-16.json
# 종료 코드 0 = API 원문(기준일 유효, 미래 판본이면 재조회) / 3 = 사본 대체 / 4 = 유효 근거 없음
uv run python scripts/law_lookup.py --help
```

## 7. 무료 로컬 음성 (선택 설치, 백엔드 기본 의존성과 분리)

```powershell
uv pip install -r requirements-voice-local.txt
uv run python scripts/voice_local_check.py --out ..\docs\pm\runs\1222\voice-local.json
# 생성된 wav를 직접 듣고 docs\voice\VOICE_COMPARISON.md 실기기 확인표에 기록
```

## 8. 로컬 서비스 실행 (브라우저·Google 연결 확인)

```powershell
# 터미널 1
$env:FIXTURES_DIR = (Resolve-Path ..\data\fixtures).Path
uv run --env-file $ENV_FILE uvicorn app.main:app --port 8000
# 터미널 2
cd ..\frontend; npm ci; $env:NEXT_PUBLIC_API_URL="http://localhost:8000"; npm run build; npx next start -p 3000
```
Google: Cloud 콘솔 승인된 리디렉션에 `http://localhost:8000/api/connectors/google/callback` 등록 → 설정 화면에서 메일·캘린더·드라이브를 각각 연결.

## 9. 실패 시 복구

| 증상 | 조치 |
|---|---|
| 종료 코드 2 (dry-run·LIVE) | 출력의 `refusals`: `provider_key_missing`·`unknown_price`·`package_missing` 해당 값 채우기 |
| 비용 상한으로 중단 | 같은 `--budget-ledger`로 상한을 올려 재실행(누적 상한 유지). 단가를 0으로 넣지 않기 |
| LangSmith `missing`만 남음 | 1~2분 뒤 같은 명령 `--compare ..\docs\pm\runs\1222\personal-$TAG-rep.json`로 재실행해 차이 확인 |
| Postgres 테스트 연결 실패 | `$env:TEST_DATABASE_URL="postgresql://사용자:비밀번호@localhost:5432/teddon_test"` 후 재실행 |
| 결과에 키가 보임 | 커밋 금지, 파일 삭제 후 키 재발급 |
