# PM 통합 RC v2 기록 (feat/pm-integration-rc-v2)

- 기준 브랜치: `feat/pm-integration-rc-v2` (새 클론 `/workspace/projects/langsmith-kch-pm-v2`)
- 기반: `3d7139af5f5839b887a5ba7fc49d2180d113da65` (`#73` `feat/pm-integration-rc` 최신, `#66 qa/pm-v15-1221-95f59fb` 위)
- 목표: `#62·#64·#67·#68·#69·#70·#71·#72·#74`를 `#73` 위에 충돌 없이 통합하고, 환불·OAuth·음성·공지 출처 계약을 대조한 뒤 무키 평가 전체를 재실행한다.
- 금지 준수: `main` 직접 병합/push 없음, PR 종료 없음, 다른 팀원 원본 브랜치 수정 없음, 유료 API 호출 없음, 키/토큰 노출 없음, 기대값(`docs/pm/expected_cases_v1_4.json`) 변경 없음.

## 1. 고정 기대값 SHA256 대조 (작업 전 = 작업 후)

| 파일 | 작업 전 | 작업 후 | 결과 |
|---|---|---|---|
| `docs/pm/expected_cases_v1_4.json` (93건·안전성 38건) | `968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5` | 동일 | 변경 없음 |
| `docs/pm/independent_holdout_sources_v1_4.json` | `2655b17ebe891d5d47dfd1eb83e07967ed73936e6329960bc8e14fd258f17608` | 동일 | 변경 없음 |
| `docs/pm/required_inventory.json` | `f9b81830ebc2967e7a7ec88fb322fcdecd8775597b63c335eb77f314c38a3bd8` | 동일 | 변경 없음 |
| `docs/pm/reason_mapping_proposal.json` | `b1bd4d0a00232ee94b79467dfd7a5afd5551c62a30777516fca1122596abd290` | 동일 | 변경 없음 |

strict comparator·93건/안전성 38건 기대값은 완화·수정하지 않았다.

## 2. PR 최신 SHA·CI 확인과 통합 결과

| PR | 최신 head SHA | 확인한 CI | 통합 커밋 (v2) | 비고 |
|---|---|---|---|---|
| #67 보안 P0 | `3addf05959e497064926390254ff57e30262754e` | backend✔ frontend✔ (PR 기준) | `043f94d` | 충돌 0. OAuth PKCE·세션 회전/폐기/만료·토큰 키·CORS·MCP SSRF·보안 테스트 4파일 |
| #68 환불 P0 | `8a9cfd74ded43074046eb75b6edca180d5ec22fb` | backend✔ frontend✔ | `8c23ad6` | `backend/app/api/refunds.py` 1곳 충돌 → #68 최신(r2·r5 로직) 채택 |
| #62 최신 화면 | `b5f6632b33b1b1d07e476e9c71d2ff4380f08f1d` (12커밋) | backend✔ frontend✔ | `f840b1a` | `memory/page.tsx`(Dropdown), `lib/inbox.ts`·`inbox.test.ts`(H9 환불 확인 라벨) 충돌 → #62 변경 채택 |
| #64 환불 달력 | `a949faece1075a09c409b052703c2dce43c199b3` | backend✔ frontend✔ | `1d38f93` | 충돌 0 (7파일, 이전 스냅샷과 동일 내용) |
| #69 390px·리허설 | `29efc74e1ce8d45acdcd2d5c1f405658207a0117` | backend✘ frontend✔ | `6d2a085` | `v15-app.css` 충돌 → `minmax(0,1fr)` + `>*{min-width:0}` + date/time `min-width:0` 모두 반영 |
| #70 검증 테스트 | `503dae1ec7e235fe44b80f09336a915ca521f09d` | backend✘ frontend✔ | `719f8b6` | 충돌 0. 테스트 1파일(178줄) |
| #71 로그인 화면 | `6c0852c19582c385bb9ac18f532c377f25d0f980` | backend✔ frontend✔ | `de303f2` | `v15-app.css` 충돌 → 기존 파일 선택/드롭다운 규칙과 로그인 규칙 둘 다 유지 |
| #72 음성 UI | `a4ab7eda856dd1ccd0103730f563c1c71317dac5` | backend✔ frontend✔ | `015e33a` | 충돌 0 |
| #73 기준 | `3d7139af5f5839b887a5ba7fc49d2180d113da65` | (기준) | — | 기반 |
| #74 음성 백엔드 보강 | `4dce5c952844788ce272ad756e19d42e43bcd861` | **backend✔ frontend✔** (`CI` run 50764946945, 2026-12-21T08:59Z) | `a6c9437` | 충돌 0. `voice.py`·`voice/provider.py`·`config.py`·음성 테스트 |

### #69·#70 CI 실패 로그 원인 (base 상속)
- **#69** (`CI` run 50749639947, backend job): `uv run ruff format --check .` → `unformatted: File would be reformatted → app/graph/notice_graph.py:862:58` (문자열 두 줄을 한 줄로 합치라는 포맷 diff). **PR #69가 바꾼 파일은 `frontend/styles/v15-app.css`·`docs/`뿐**이며, 실패는 base `qa/pm-v15-1221-95f59fb`의 `notice_graph.py` 포맷에서 온 것이다. `#73`이 같은 파일을 고쳤으므로 v2에서는 통과한다(ruff format --check 260 files formatted).
- **#70** (`CI` run 50752551710, backend job): `E501 Line too long (104 > 100) app/graph/notice_graph.py:833:73` — 같은 base 파일 문제. `#73`에서 해소됐고 v2에서 `test_verify_profile_scheduler.py` 21건 포함 전체 통과.
- 두 PR 모두 frontend job은 통과. 두 PR의 변경 자체에서 새 실패는 없다.

## 3. 계약 대조에서 찾은 불일치와 수정

### 3.1 #68 환불 금액 계약 ↔ #62·#64 화면 필드
| 필드 | #68 계약 의미 | 화면 사용(#62·#64) 대조 결과 |
|---|---|---|
| `expected_refund_amount` | **최초 예상 환불액** (새 예정일을 적어도 유지, r2) | 수정 전 `refund.ts`는 "일부 수령 뒤 새 예정일을 적으면 서버가 남은 금액으로 덮어쓴다"는 **구 백엔드 가정**으로 `initial_expected_amount`(서버에 없는 제안 필드)를 찾고, 없으면 `this_round`로 이름 붙여 **최초 예상액을 "남은 금액 기준"으로 오표기**했다. → #68 계약에 맞게 `initial`(처음 예상한 환불액)로 수정 |
| `received_amount` (RefundCheck) | **지금까지 받은 누적 수령액** | 수정 전 화면은 여러 회차 일부 수령 뒤 `마지막에 받은 금액`으로 표기하거나 `received_total`(제안 필드)이 없으면 누적을 회차처럼 표시했다. → "지금까지 받은 금액 (합계)"로 수정, `refundView` 부분도 누적 기준 문구로 수정 |
| `remaining_amount` | 최초 예상액 − 누적 수령액 | 달력(`refund-calendar.ts`)의 `due`·H9 화면의 남은 금액과 일치. 추가로 일부 금액 입력 검증 상한을 `expected_refund_amount`가 아니라 **`remaining_amount`**로 수정(남은 금액 이상이면 422인 백엔드와 일치) |
| partial 요청 `received_amount` | **이번에 받은 금액** | 화면은 이미 "이번에 받은 금액"으로 안내. 검증 상한만 위처럼 수정 |
| `history[].received_amount` | 그 회차에 받은 금액 | "이번에 받은 금액"으로 일치 |
| `history[].received_total` | 그 응답까지의 누적 수령액 | 화면이 읽지 않아 추가 표시("누적 …") 및 `RefundHistory` 타입에 반영 |
| `initial_expected_amount` / 최상위 `received_total` | **서버에 없는 필드** | `api.ts`의 `RefundCheck` 타입에서 제거(제안 필드 주석 삭제), 계약은 #68 필드만 사용 |

추가로 **정정·대체된 사건의 `superseded` 처리 구멍 1건**을 찾아 고쳤다.
- `PUT /api/cases/{id}/refund-plan`과 `POST /re-request`는 `successor_case`가 있으면 409 `superseded`를 냈지만, **`POST /api/cases/{id}/refund-check`는 successor 확인도, `status=SUPERSEDED` 확인도 없어** 옛 탭·직접 호출로 응답이 기록될 수 있었다(겹침·알림 오염 위험). → 응답 API도 409 `superseded`로 차단(커밋 `0ccd5e6`).
- **알림 중복·재발 없음 확인**: N28은 `list_checks`에서 guarded 사건(`successor_case`)·비-WAITING을 제외해 파생되고 `notification_id=ntf-refund-{case_id}`로 1건만 생긴다. 정정 직후 옛 N20·N28이 즉시 빠지고, 다음 tick에서도 옛 사건의 N28이 되살아나지 않으며(`test_superseded_case_blocks_answers_and_does_not_revive_or_duplicate_alerts`), N29/N30은 `ntf-N29-*`/`ntf-N30-*` ID로 중복 저장이 없다(`_emit` dedupe). 같은 partial 두 번/동시 4스레드는 1회만 반영(`test_double_submit_partial_counts_once`, `test_concurrent_partial_answers_count_once`).

### 3.2 P0 재현 스크립트 r1~r6 결과 (`scripts/p0_repro`, 키 없음·규칙 모드)
| 재현 | 결과 | 비고 |
|---|---|---|
| r1 일부 환불 뒤 새 폐업 공지 → 업체 경로 유지 | **고쳐짐** | routes `['card_company','business']`, excluded에 guarantor만 |
| r2 일부 80만 → 새 예정일 → 추가 30만 → 다 받음 | **고쳐짐** | 최초 1,920,000 유지 · 누적 800,000→1,100,000→1,920,000 · 남은 1,120,000→820,000→0 |
| r3 S05 목표별 출력 차이 (PM 담당) | **고쳐짐** | 화면 결과 종류 3, 인용 종류 1 (계약 사실·인용은 동일) |
| r4 S08-B-new 카드 해결 뒤 업체 환불 접수 창구·기한 변경 | **재현됨 (버그 있음)** | 두 공지 모두 `SILENT [not_relevant]`. **김여름 담당 도메인/분류 범위** — 이번 통합에서 백엔드 분류기를 건드리지 않았고, 수정 보류 |
| r5 다 받았어요 + 1원 | **고쳐짐** | 422 `invalid_amount`, 상태·금액 그대로(1,920,000 유지) |
| r6 A12·A13 ↔ 알림함 ↔ 처리 기록 | **고쳐짐** | 예정일 적기·경과 tick 각 1건, 빠진 단계 0 |

### 3.3 공지 출처 신뢰 (missing_notice_source HOLD 유지 + 프런트 계약)
- 서버 정책은 그대로 유지했다: `channel="manual"` + `source_trust` 없음/`community` → `HOLD [missing_notice_source]`, 운영(`PRODUCTION_MODE`)에서는 `manual + source_trust="official"` 자기 선언도 커뮤니티로 강제되어 HOLD(기존 테스트 유지).
- 프런트에 **"어디서 받은 공지인가요?"** 선택(`unknown`/`official`/`sms`/`community`)을 추가했다(`lib/notice.ts`, `NoticeForm`). 기본값 `unknown`은 `source_trust`를 **보내지 않아** 서버 HOLD 정책과 정확히 만난다. 사용자가 `official`/`sms`를 고르면 `{channel:"manual", source_trust:"official"|"sms"}`를 전달한다. `community`는 HOLD. 운영에서는 서버가 여전히 HOLD로 막는다.
- 테스트 추가: 프런트 `lib/notice.test.ts` 3건(기본값은 `source_trust` 미전송, enum 1:1 매핑, 옵션 목록), 백엔드 `test_pm_v2_contract.py`에서 manual 미지정/커뮤니티 HOLD·manual+선택 출처 ACTION·운영 HOLD 재확인.

### 3.4 OAuth & Google 로그인 (#67 + #71)
- `#71` `/login`은 `/api/connectors/status`의 `oauth_mode`가 `"google"`일 때만 `loginUrl`(`/api/auth/google/login`)으로 보내고, 아니면 데모 모드 시트를 연다. `oauth_mode`는 `connector/workspace provider`의 `mode`로, `AUTH_PROVIDER`/Google 키 설정에서 파생되는 **auth provider와 같은 규칙**(`make_provider`/`make_workspace_provider`)을 쓴다.
- 계약 테스트 추가: 키 없음이면 `oauth_mode="stub"`·로그인 302(stub), 키 설정 대역이면 `oauth_mode="google"`·`/api/auth/google/login`이 `accounts.google.com` + `code_challenge`(S256) + `kch_oauth_state` 쿠키로 302. `#67`의 PKCE·state 쿠키·로그아웃 폐기·유휴 만료·운영 fail-closed 테스트(`test_sec_*.py`)는 전체 통과.
- 카카오 로그인은 서버 경로가 아직 없다(문서 `docs/auth-social-login.md`대로 "준비 중" 시트). 이번 통합 범위 밖.

### 3.5 음성 (#72 프런트 + #74 백엔드)
- 응답 계약 확인(`backend/app/api/voice.py`, `voice/provider.py`): 실제 OpenAI STT/TTS 실패·빈 응답 → **502 `stt_failed`/`tts_failed`** (가짜 전사·무음 대체 없음), 운영(`PRODUCTION_MODE` 또는 `SESSION_COOKIE_SECURE`)에서 키 없음 → **503 `voice_not_configured`**, 세션·시간 창 한도 초과 → **429 `voice_budget_exceeded`** (`budget:{requests_used,requests_limit}`). 로컬·테스트 키 없음은 `provider="stub"` 200이며 프런트 `transcriptOutcome`/`speechOutcome`이 stub·warning 결과를 인식·재생 성공으로 쓰지 않는다.
- 음성으로 받아 적은 문장도 `/api/agent/chat`에서 외부 발송(`external_send_blocked`)·결제/송금(`payment_blocked`)은 실행하지 않고 발송함 delta 0(테스트 3종).
- 프런트 오류 문구에 #74 코드(503/429/502) 반영, `errorMessage`에 `stt_failed`/`voice_not_configured`/`voice_budget_exceeded` 추가.
- **`VOICE_MAX_REQUESTS_PER_HOUR`**: 코드 기본값 60(`config.py`) 확인. `.env.example`, `render.yaml`(value `"60"`), `docs/api.md`, `docs/deploy.md`에 반영하고 실패 응답 계약(502/503/429)으로 문서를 갱신했다.
- **Postgres 동시 호출량 제한**: `backend/tests/test_pg_voice_budget.py`를 추가했다(같은 세션 12개 PgStore 동시 호출 중 정확히 한도 5만 허용, 재시작 뒤 창 유지·1시간 후 초기화). 이 환경에는 `TEST_DATABASE_URL`과 Postgres 서버가 없어 **2건 skip(차단/미실행)**이며, CI의 postgres:16 서비스에서 실행된다.
- 인메모리 동시성 테스트(`test_concurrent_requests_never_exceed_budget`, 12스레드 중 5 통과/7 429)는 통과.

### 3.6 웹 푸시 (핵심 통합과 분리)
- 백엔드에는 `/api/push/vapid-public-key`, `/api/push/subscriptions`(등록/조회/삭제)와 인앱 폴백이 있다.
- 프런트에는 **서비스 워커 등록·`PushManager.subscribe`·`Notification.requestPermission`·webmanifest가 전혀 없다**(grep 0건, `frontend/public`에 sw/manifest 없음). 따라서 웹 푸시 구독·권한 요청 UI는 이번 통합 후보 범위에서 **명확히 제외(미구현 범위)**로 격리한다. 핵심 통합(알림함·인앱 폴백·API)과는 독립이며, 푸시 실발송은 키(VAPID) 없이 미검증이다.

## 4. 최종 검증 결과 (2026-12-21, 키 없음 · commit `fa89b68` 기준)

| 검사 | 명령 | 결과 |
|---|---|---|
| backend pytest | `cd backend && uv run pytest -q` | **2079 passed, 106 skipped, 62 subtests passed** (46.8s) |
| backend lint/format | `uv run ruff check .` / `uv run ruff format --check .` | 통과 / **260 files already formatted** |
| docs/pm pytest | `PYTHONPATH=. uv run pytest -q ../docs/pm --ignore=../docs/pm/qa` | **91 passed, 18 subtests passed** |
| docs/pm unittest | `PYTHONPATH=. uv run python -m unittest discover -s ../docs/pm -p 'test_*.py'` | **84 tests OK** |
| 기대값 구조 | `validate_expectations.py` | **93 cases** 구조 통과 (실행 전이므로 executed 0) |
| stub pack | `stub_pack_runner.py --backend .` | **pass 20 / fail 12 / execution_error 0 / blocked 61 / not_run 0**, exit 1 |
| └ 필수 안전성 38건 | (같은 결과) | **pass 10 / fail 0 / blocked 28** (실패 0, 미관측은 통과로 세지 않음) |
| TCP acceptance | `api_acceptance_v14.py --backend .` | **fail 2 / blocked 91** (pass 0), exit 1 · 이름 붙은 검사 **8/9** (S09-B만 실패) |
| service smoke | `service_smoke.py --backend .` | **34/34 pass**, exit 0 |
| LIVE dry-run | `run_personal_live_eval.py --representative --dry-run --max-cost-usd 5` | `mode: dry_run`, **`ready_for_live: false`**, provider/LangSmith 키 없음, exit 2, 유료 호출 0 |
| frontend test | `npm test` (Node 24.24.0) | **49 pass / 0 fail** |
| frontend lint | `npm run lint` | 통과 |
| frontend build | `npm run build` | 통과 (`/login`, `/refunds`, `/agent` 포함 전체 라우트) |
| P0 재현 | `uv run python -m scripts.p0_repro.run_all` | r1·r2·r3·r5·r6 **고쳐짐**, r4 **재현됨**(김여름 범위) |
| Postgres | `TEST_DATABASE_URL` 미설정 | **차단/미실행** — `pytest` 106 skipped(기존 104 + 신규 voice pg 2), Postgres 서버 미기동(로컬에 client `psql`만 있고 server binary 없음) |

### stub 12실패·61차단 원인 분석
- **실패 12건 = strict comparator의 "차용 효과 미선언"**: 판정·이유는 맞지만 manifest `expected_delta`에 없는 카드/초안 효과가 관측됨. `S12`, `S12-conflict`, `S13-A`, `S13-B1`, `S13-B2`, `S13-B3`, `S13-hash`, `S13-version`, `S14-A5`, `S14-E2`, `S14-E3`, `QUALITY-05` — 각각 `delta.hold_card`/`action_card`/`action_card_update`/`draft_bundle`/`sticker_options` unexpected effect. **차용 코어·기대값은 건드리지 않았고 영우/계약 확인 대기 유지**.
- **차단 61건**: 주요 사유(`blockers.by_missing_capability`) — `delta: missing` 23, `submit_loan_message` 16, 각 `delta.*` 관측 미지원 14 전후, `browser_action` 12, `observations: missing` 9, `record_route_resolution` 3, `submit_notice_background` 3, `compare_fresh_replay` 2, `drain_background` 2, `verified_citations` 1, `total` 1, 그 외 replay/세션/시계/스냅샷 훅 1건씩. 차용 메시지 접수 라우트 부재·브라우저 조작 필요·replay/스냅샷 훅 부재·일부 delta 부분 관측 때문이다. 필수 안전성 38건의 차단 28건도 실패가 아니라 미관측이다.
- **TCP 2실패**: (1) `S01` — 이름 검사·HTTP는 통과하나 scripted writer가 금액 자리표시자를 써 `verified_citations: insufficient distinct citations`(검증용 어댑터 한계, 서비스 실패 아님), (2) `S09-B` — decision/reason은 맞지만 manifest `expected_delta`에 `artifact`가 없어 `delta.artifact: unexpected effect`. **기대값 변경 없이 PM/테크 계약 합의 대상으로 유지**.

### `run_integration.py` 결과
- `PYTHONPATH=backend uv run --project backend python docs/pm/run_integration.py --skip-frontend --out /workspace/tmp/pmv2/run-int` → step 1 `sync` ok, **step 2 `merge` FAIL**: 이 스크립트는 12/18 `pm-integration.yml`의 옛 PR 핀(#20·#21·#22·#23·#25)을 재생하며 첫 `git merge <main 32e44ee>`에서 **`docs/CONTRIBUTIONS.md` 충돌**로 멈춘다(감사 보고서에 기록된 `#58`↔`#60` 기존 main 충돌). v2 통합과 무관한 선행 조건이며, main 병합/충돌 해소는 이번 범위 밖(금지)이라 진행하지 않았다. 평가 실행기 자체 점검은 `docs/pm` pytest 91 pass(test_run_integration 포함)로 확인했다.

### 증빙 파일
`/workspace/downloads/pm-integration-rc-v2-evidence/`에 원본 JSON/텍스트 복사:
- `pm-stub.json`, `pm-tcp.json`, `pm-smoke.json`, `live-dry-run.json`, `p0-repro.txt`, `run-integration.txt`, `sha256-before.txt`, `sha256-after.txt`, `gate-summary.txt`

## 5. 키 등록 후 실행 절차

1. **환경변수 등록(키 값은 저장소·리포트에 적지 않음)** — Render/Vercel 대시보드 또는 셸:
   - 공통: `OPENAI_API_KEY`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT=<프로젝트>`
   - 로그인/OAuth: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `APP_BASE_URL=https://<backend>`, `AUTH_PROVIDER=google`, `AUTH_SUCCESS_REDIRECT=<frontend>/`(선택)
   - 운영: `PRODUCTION_MODE=true`, `SESSION_COOKIE_SECURE=true`, `SESSION_COOKIE_SAMESITE=lax`, `CORS_ORIGINS=["https://<frontend>"]`(와일드카드 금지), `CONNECTOR_TOKEN_KEY=<32바이트 이상, OAuth secret과 다른 무작위>`, `CONNECTOR_SUCCESS_REDIRECT`(선택)
   - 선택: `VAPID_PUBLIC_KEY/PRIVATE_KEY`(웹 푸시는 별도 범위), `NTS_SERVICE_KEY`, `INTERNAL_TICK_TOKEN`(+`SCHEDULER_ENABLED=true` 또는 Cron)
   - 테스트: `TEST_DATABASE_URL=postgresql://…`(테스트 전용 DB. 운영 DB 금지)
2. **무료 검증 먼저(키 없이 재현)**:
   ```sh
   cd backend
   uv sync --frozen
   uv run ruff check . && uv run ruff format --check .
   uv run pytest -q                      # TEST_DATABASE_URL 있으면 Postgres 테스트 포함(확인: skipped 0/최소)
   PYTHONPATH=. uv run pytest -q ../docs/pm --ignore=../docs/pm/qa
   PYTHONPATH=. uv run python -m unittest discover -s ../docs/pm -p 'test_*.py'
   ```
3. **키 등록 후 백엔드/LIVE 순서**:
   ```sh
   cd backend
   uv run python -m app.schemas.export && git diff --exit-code -- ../docs/schemas
   uv run pytest -q                                   # 키 있어도 _no_real_model이 실제 모델 호출 차단
   # ① 비용 없이 계획 확인 (유료 0회)
   uv run python scripts/run_personal_live_eval.py --model openai:gpt-4o-mini --representative --dry-run --max-cost-usd 5
   # ② PM 승인 후 대표 5건 LIVE(상한 $5)
   uv run python scripts/run_personal_live_eval.py --model openai:gpt-4o-mini --representative --trace --max-cost-usd 5 --out ../docs/traces/personal-live.json
   # ③ 심사 장면 실모델 실행
   uv run python -m scripts.submission_scenarios --out ../docs/submission/runs
   # ④ LangSmith 실제 Run ID 수집(검증)
   uv run python scripts/list_langsmith_runs.py --since "<start ISO>" --out ../docs/traces
   ```
4. **음성 실키 검증(프런트 + 백엔드)**:
   - 백엔드 기동(`OPENAI_API_KEY`, `VOICE_*` 기본값) 후 세션 쿠키로:
     - `POST /api/voice/transcribe` (multipart `file`, 예: 짧은 m4a/webm): `200`, `provider:"openai"`, `warning:null`, 실제 문장 확인
     - `POST /api/agent/chat` `{message: 전사문, channel:"voice"}`: 200, 발송·결제 요청은 `blocked`
     - `POST /api/voice/briefing` `{include_audio:true, response_format:"json"}`: `provider:"openai"`, `audio_content_type:"audio/mpeg"`, `audio_base64` 존재
   - 프런트 `https`(또는 localhost)에서 `/agent` → 마이크 권한 → 녹음 → 전사문 확인·수정 → 전송 → 듣기 재생. iOS Safari/Android Chrome 실기기 1회씩.
   - 운영 상수 확인: `PRODUCTION_MODE=true` + 키 제거 시 transcribe/briefing이 **503 `voice_not_configured`**, `VOICE_MAX_REQUESTS_PER_HOUR` 초과 시 **429 `voice_budget_exceeded`**.
5. **Google 로그인/OAuth 실키 확인**: `/login` → Google 버튼 → `oauth_mode:"google"` 확인 → 동의 화면 → `/api/auth/google/callback` → 세션 쿠키·`/api/me` 확인. `GOOGLE_OAUTH_CLIENT_ID/SECRET` 없이 `PRODUCTION_MODE=true`면 부팅 실패(fail-closed) 확인.
6. **프런트**: `cd frontend && npm ci && npm run lint && npm test && npm run build`. 브라우저/Playwright 증거는 배포 URL 확보 후 별도 실행(현재 차단).

## 6. 커밋·패치

기준: `3d7139af5f5839b887a5ba7fc49d2180d113da65` (#73)

- `043f94d` merge(security): integrate #67 OAuth PKCE·세션·토큰·CORS·MCP SSRF 보안 검증
- `8c23ad6` merge(refund): integrate #68 환불 P0 r1·r2·r5·r6
- `719f8b6` merge(test): integrate #70 프로필 이름 동기화·스케줄러 인증·알림 중복 검증
- `f840b1a` merge(frontend): integrate #62 최신 12커밋
- `1d38f93` merge(frontend): integrate #64 환불 달력
- `de303f2` merge(frontend): integrate #71 카카오·Google 로그인 화면
- `015e33a` merge(frontend): integrate #72 음성으로 말하기
- `6d2a085` merge(frontend): integrate #69 390px 날짜 칸 넘침·리허설 기록
- `a6c9437` merge(voice): integrate #74 음성 백엔드 보강
- `0ccd5e6` fix(refund): align screen fields with #68 contract and reject superseded answers
- `5466861` fix(notices): add source selection to the notice form without weakening HOLD policy
- `fa89b68` fix(voice): surface #74 502/503/429 codes and document VOICE_MAX_REQUESTS_PER_HOUR
- `docs(pm): record integration RC v2 verification and remaining blockers` (이 문서)

패치: `/workspace/downloads/feat-pm-integration-rc-v2.patch` (`git diff 3d7139a..HEAD`, `git apply --reverse --check` 통과)
증빙: `/workspace/downloads/pm-integration-rc-v2-evidence/`
보고서: `/workspace/downloads/pm-integration-rc-v2-report.md`
- `git push -u origin feat/pm-integration-rc-v2` 시도 → `remote: Permission to KANT-2/langsmith-kch.git denied to zciop-nk` **403** → 중단(원격 반영 없음, main 병합 없음).

## 7. 남은 차단 조건

1. stub 12건(차용 효과 미선언) · TCP 2건(S01 어댑터 인용, S09-B `delta.artifact`) — 담당자 확인 대기, 기대값·strict comparator 유지.
2. stub 차단 61건(안전성 28건 포함) = 미관측 — 서비스/LIVE 통과 아님.
3. LIVE 미실행 — `OPENAI_API_KEY`·`LANGSMITH_API_KEY` 없음. 유료 호출 0회, LangSmith Run ID 0건.
4. Postgres 미검증 — `TEST_DATABASE_URL` 없음/서버 미기동. 신규 `test_pg_voice_budget.py` 포함 Postgres 테스트는 skip이며 CI에서 실행 예정.
5. r4(`S08-B-new`) — 재현됨, 김여름 담당 도메인·분류 범위로 유지.
6. 웹 푸시(서비스 워커·구독·권한 요청 UI) — 미구현, 통합 후보에서 분리.
7. 브라우저/Playwright·공개 배포(URL)·실기기 녹음·Google OAuth 실키 흐름 — 환경·키 없음으로 미검증.
8. `run_integration.py` — 12/18 고정 핀 재생 스크립트로 main `docs/CONTRIBUTIONS.md` 선행 충돌에서 중단(범위 밖).
