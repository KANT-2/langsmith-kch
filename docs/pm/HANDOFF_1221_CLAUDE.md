# 통합 작업 인계 (2026-12-21 21시대, 브랜치 `claude/v15-final-integration`)

기준: #79 `7a1fc0f`. 이 브랜치는 #79 위에 커밋을 얹었고 팀원 브랜치·main은 건드리지 않았어요. 원격 푸시 완료, **PR #81**(base `review/v15-main-rc78`, 병합 보류). CI(backend·frontend·PM manifest) 통과.

## 커밋 (기능 단위)

| 커밋 | 내용 | 검증 |
|---|---|---|
| `d6644c2` | stub 평가기: 공지 사례의 카드·초안·outbox·외부 소켓·인용 효과를 소유 세션 경로로 관측 | PM 테스트 92→97 |
| `4c261b3` | #79 재현 결과·93건 CSV·계약 변경 제안(미적용) `eval/results/2026-12-21/claude-rc79/` | — |
| `f5b8217` | **#35 병합** (여름 커밋 5개 보존): 가상 사용자 A·B·C·D, 재생 이벤트 9건, 검색 평가 40문항 | data 테스트 37 |
| `70f167d` | BM25 Hit@3 실측 0.667 / MRR@3 0.544 (Dense·Hybrid 키 없어 미측정) | — |
| `add323f` | Render 데모 이용권 `tests/fixtures`(A만) → `data/fixtures`(A·B·C·D) | 로컬 `/api/passes` 4건. 이미지 빌드 미검증 |
| `2e4984d` | **보안**: 운영에서 공개 공지 경로의 채널 이름으로 공식 출처 주장 차단 | 회귀 6건 |
| `f2d1350` | #35 테스트 E501 정리 | ruff 통과 |
| `d7c4e81` | 홈 이번 주 기한 중복처럼 보이던 줄에 이용권 주인 표시 | 브라우저 |
| `afa3ff6` | 정정으로 대체된 옛 사건 화면에 안내·최신 사건 이동 | 브라우저 |
| `8e91877` | 실제 브라우저 검증 기록 `docs/pm/qa/browser-rc79-claude/` | — |
| (이후) | 환불 예정일 도움말을 서버 정책(당일은 안 지남)에 맞춤, 브라우저 추가 흐름(A·B·C·D 개인화·키보드·새로고침·환불 일부→전액·격리) | 브라우저 |

## 최신 검증 (이 브랜치 HEAD, 키 없음)

| 항목 | 결과 |
|---|---|
| 백엔드 pytest (Postgres 16 포함) | 2,231 passed, 0 skipped |
| PM 평가 테스트 | 97 passed (unittest 89 OK) |
| ruff check · format | 통과 |
| 프런트 test · lint · tsc · build | 49 passed · 통과 · 통과 · 통과 |
| stub 93건 | 25 pass / 21 fail / 47 차단 (전: 20/12/61) |
| stub 필수 안전성 38건 | 14 / 1 / 23 (전: 10/0/28) |
| 엄격한 TCP | 0 / 1 / 92 (실행기 미변경) |
| 실패 21건의 종류 | 전부 "결정·이유 일치 + 계약에 없는 카드·초안 효과" (결정·이유 오류 0) |
| 실제 브라우저 | 80회 폭 점검 가로 넘침 0, HOLD·ACTION·승인·정정 흐름 통과 |
| LIVE · LangSmith Run | **0건** (키 없음) |

## 보안 수정 상세 (`2e4984d`)
수정 전 재현: `PRODUCTION_MODE=true`에서 `channel=group_chat|sms|email|replay|status_lookup` + `source_trust=official`(또는 없음)으로 POST `/api/notices` → 6개 조합 모두 ACTION, 요청서 2건. 화면은 `manual`만 보내 영향이 없었지만 API 직접 호출로 우회 가능했어요. 지금은 운영에서 공개 경로 공지는 모두 COMMUNITY → HOLD. Gmail·사업자 상태 조회는 서버 내부 경로라 그대로예요.

## PM 결정 필요 (기대값은 안 바꿈)
1. 계약 변경 제안 P-1~P-3 (`eval/results/2026-12-21/claude-rc79/README.md` 4절): HOLD/ACTION 카드 효과, S09-B·S05 초안 수 선언. 승인 시 실패 21건 대부분이 통과로 바뀔 수 있어요.
2. S14-E2: 상대가 "갚았다"고 한 뒤 상환일 점검이 같은 이유의 HOLD 카드를 하나 더 만드는 것이 의도인지 (중복 알림 여부).
3. 운영 데모의 ACTION 장면 경로: 운영에서는 화면 입력이 전부 HOLD예요. ACTION은 로컬 비운영 녹화 또는 서버 내부 경로로 보여 줘야 해요.

## 외부 설정·승인 필요
- `OPENAI_API_KEY`, `LANGSMITH_API_KEY`(+ `LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT`): LIVE 5건·LangSmith Run·Dense/Hybrid 검색·Deep Agents 실호출 전부 이것에 막혀 있어요. 실행 절차 `docs/submission/LIVE_RUNBOOK.md`
- Render: 이미지 재빌드 후 `/api/passes` 4건 확인, `CORS_ORIGINS`를 실제 Vercel 주소로, Google OAuth 리디렉트 URI
- 모델: 기본값 `gpt-4o-mini` / `text-embedding-3-small` 유지. 역할별 비교는 키 확보 후 실측, 고비용 모델 전환은 PM 승인 전 안 함

## 남은 작업 (우선순위)
- P0: LIVE 5건 + LangSmith Run ID 기록 (키 필요) · 계약 제안 결정 후 재실행 · 엄격한 TCP 실행기 관측 확대(84건 실행 검사 없음) · 브라우저 미검증 항목(세션 만료 안내 문구, 차용 등록 화면, 음성·OAuth) · 설명서·영상의 수치를 이 표로 갱신
- P1: 음성·OAuth·Gmail·Calendar·Drive 실연동 (키·계정 필요), 24px 미만 터치 영역 3곳

## 재실행 명령
```sh
# Postgres 포함 백엔드
cd backend && uv sync && TEST_DATABASE_URL=postgresql://USER@HOST:PORT/DB uv run pytest -q
uv run python -m pytest ../docs/pm/test_*.py -q
uv run python ../docs/pm/stub_pack_runner.py --backend . > /tmp/stub.json
uv run python ../docs/pm/api_acceptance_v14.py --backend . > /tmp/tcp.json
uv run --project . python ../eval/experiments/hit_at_3.py --tag <tag>
# 프런트
cd frontend && npm ci && npm test && npm run lint && npm run build
# 브라우저 (백엔드 18106, 프런트 13106 실행 후)
node docs/pm/qa/browser-rc79-claude/flow.mjs /tmp/flow   # playwright-core 필요
```
