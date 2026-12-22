# §07 G01~G05 외부 연동·운영 구조 + §08 H01~H04 UI/UX 4폭 검수 — 완료 보고 (2026-12-22)

기준: `feature/v15-agent-intelligence-rc2` #93 HEAD `c0101c6` → 브랜치 `feat/v15-integrations-ui-qa`
(#92·#93·#94·main 수정·병합·push 없음. 실제 배포·외부 발송·실제 계정 인증·유료 API 호출 없음.)

## G01 Google 연동 — 보완 완료
| 요구 | 구현 | 테스트 |
|---|---|---|
| 최소 권한 | 읽기 전용 3스코프 + 기능별 동의(`?capability=`) | `test_connectors_api.py`, `test_sec_oauth.py` |
| 토큰 암호화 | HMAC-SHA256 스트림+태그, 운영 전용 키 강제 | `test_connect…`, `test_sec_tokens.py` |
| 토큰 갱신 | 만료 60초 전 refresh, 성공 시 토큰 교체 | `test_g01_google_connect.py::test_successful_refresh_replaces_token` |
| 연결 해제·권한 철회 | `DELETE`가 Google revoke endpoint 호출 후 로컬 삭제(실패해도 삭제), `connector_audit` 기록 | `test_disconnect_revokes_provider_token_and_audits`, `test_disconnect_still_clears_local_token_when_revoke_fails`, `test_google_revoke_http_adapter…` |
| OAuth state | HttpOnly 쿠키 state + PKCE S256 대조·재사용 차단 | `test_sec_oauth.py::test_callback_state_checks` |
| redirect URI 검증 | `validate_redirect_uri` — https·APP_BASE_URL 같은 origin·userinfo/쿼리/프래그먼트 차단, 운영에서 Host 헤더 무시 | `test_validate_redirect_uri_*`, `test_production_…`, `test_redirect_uri_is_pinned_to_app_base_url` |
| 사용자별 격리 | 세션 저장소별 토큰 문서 | `test_tokens_are_per_session` |
| 실패·재인증 | refresh 실패/리프레시 토큰 없음 → 409 `reauth_required`(+`reason`·`reconnect_url`), 토큰에 `reauth_required` 표시 → status `needs_reauth`·`reauth_reason`, 다시 연결 시 해제, 감사 기록 | `test_refresh_failure_marks_reauth_required…`, `test_expired_without_refresh_token_marks_reauth` |
| 운영 callback 설정 | `validate_deployment`: https APP_BASE_URL·redirect 설정값 https 검증, `docs/deploy.md`에 두 callback URI 등록 안내 | `test_sec_deploy.py`, `test_g04_push_ops.py::test_production_config_validates…` |

## G02 공개 데이터 — 신규 보완 완료 (`app/publicdata/`, `api/publicdata.py`)
- **국세청**: `POST /api/public-data/bizstatus/lookup` — odcloud `POST /api/nts-businessman/v1/status` 계약 그대로(serviceKey·returnType=JSON, body `{"b_no":[...]}`), 응답 검증 후 `StatusLookup` 정규화. 기존 `POST /api/bizstatus/scan`은 `provider_source`·`live_lookup`을 표시해 가짜 명부를 실제 조회로 표시하지 않는다.
- **한국소비자원 소비자 피해구제 정보**: `GET /api/public-data/consumer-disputes` — `CONSUMER_AGENCY_API_URL`(활용신청 후 받은 odcloud URL) + 포털 키로 `page·perPage·returnType=JSON` 호출, 응답 행 검증·정규화(`receipt_date·region·item·claim_reason·result·sales_type`+`raw`), 검색어는 클라이언트 필터(명시).
- **카카오 로컬**: `GET /api/public-data/local/search` — `GET https://dapi.kakao.com/v2/local/search/keyword.json` + `Authorization: KakaoAK <REST_API_KEY>`, `query·size·page·x·y·radius·category_group_code` 검증, `documents` 정규화.
- **공통**: TTL 캐시(실패 미캐시, cached provenance) · 소스별 분당 호출 제한(429 `rate_limited` + Retry-After, 업스트림 429는 `upstream_rate_limited`) · 오류 매핑(401/403→502 `upstream_auth_failed`, 400→422, 5xx→502, 형식→502 `bad_response`, 연결→502 `upstream_unreachable`) · 출처 `provenance`(source_name·provider·endpoint(키 제외)·retrieved_at·cached·attribution·license·docs_url) · 세션별 감사(`public_data_audit`, 검색어는 해시만) · **키 없으면 409 `connection_pending` + 상태 `connection_pending`/`missing_env`** · `external_pending`(바디코디·스튜디오메이트·네이버 예약·오픈뱅킹·마이데이터는 권한 확보 전 외부 대기).
- 테스트: `tests/test_g02_publicdata.py` (25건) · 픽스처: 가짜 opener만 사용(네트워크 없음).

## G03 MCP — 보완 완료 (`connectors/mcp.py`, `api/connectors.py`, `schemas/connectors.py`)
- **서버 수정**: `PATCH /api/connectors/mcp/servers/{id}`(이름·url·transport·tools·allowlist·auth_token·clear_auth·protocol_version, `updated_at`), 도구가 빠지면 허용목록 재검증.
- **프로토콜 협상**: 지원 버전 `2024-11-05`·`2025-03-26`·`2025-06-18` 검증(등록 422 / discover 응답 502 `unsupported_protocol_version`), `Mcp-Session-Id`·`MCP-Protocol-Version` 헤더, Streamable HTTP 단일 SSE 응답.
- **스키마 검증**: 도구 이름 정규식·설명 상한·`input_schema`(객체·최상위 object·8KB) 등록 시 검증, 호출 인자는 `required·type·enum·min/maxLength·minimum/maximum·additionalProperties·items·maxItems`로 검증(422 `invalid_arguments`). 인자 16KB, 응답 256KB.
- **SSRF/DNS rebinding**: 기존 사설 IP·축약 IPv4·매핑 IPv6·DNS 재확인·리디렉트 차단에 **연결 소켓 상대 IP 재확인(`_verify_peer`)** 추가.
- **실패 복구**: 일시적 네트워크 오류 1회 재시도 후 502, 토큰 복호화 실패 409 `reauth_required`.
- **감사 기록**: 모든 `tools/call` 시도(성공·차단·인자 오류) `mcp_audit` + `GET /api/connectors/mcp/audit`(인자 원문 대신 크기·SHA-256, 최근 200건).
- 테스트: `tests/test_g03_mcp_hardening.py` (10건), 기존 `test_connectors_api.py`·`test_sec_tokens.py` 그대로 통과.

## G04 웹 푸시·스케줄러 — 보완 완료
- **프런트(신규)**: `frontend/public/sw.js`(push·notificationclick·pushsubscriptionchange), `public/manifest.webmanifest`, `lib/push.ts`(+`lib/push.test.ts` 6건), `components/push-settings.tsx` — 설정 화면 "기기 알림 (웹 푸시)" 카드(권한 상태·연결된 기기 수·켜기/끄기·미지원/서버 미설정/차단/오류 안내·다시 불러오기).
- **백엔드**: `GET /api/push/status`(configured·subscription_count·expired_pruned·service_worker), `GET /api/push/subscriptions`에 `count`·`expiration_time`, **만료 구독 정리**(status·목록·발송·tick), 발송 5xx/네트워크 **1회 재시도** + `attempts`를 `push_log`에 기록, 404/410 구독 삭제.
- **스케줄러**: tick이 만료 구독 정리·`scheduler_state/last_tick` 기록. tick 멱등성으로 재시작·장애 뒤 빠진 알림 복구(테스트 고정). `SCHEDULER_ENABLED=true` 운영에서 `INTERNAL_TICK_TOKEN` 없으면 시작 실패.
- 테스트: `tests/test_g04_push_ops.py` (10건) + 기존 `test_push_wave3.py`·`test_push_endpoint_policy.py`·`test_scheduler_tick.py` 통과.

## G05 운영 보안·복구 — 보완 완료
- **헬스체크**: `/health` 기존 4필드 유지 + **`GET /health/ready`**(database kind/ping·durable, scheduler, connectors, public_data, config, checked_at — 비밀값 없음, DB ping 실패 시 degraded).
- **환경변수 검증**: redirect URL https, VAPID 짝·subject, 공개 데이터 URL https, scheduler+token 규칙 추가(기존 검증 유지). 테스트: `test_g04_push_ops.py::test_production_config_validates…`, `test_sec_deploy.py`, `test_pm_release_contract.py` 그대로 통과.
- **PG 마이그레이션/영속성/동시성/outbox**: 기존 구현(`init_db`, `pg_store.py`, advisory lock, PG 테스트) 유지 — 이번 환경에서는 `TEST_DATABASE_URL`이 없어 PG 테스트 114건 skip(CI PG16 서비스에서 실행). `/health/ready`의 `database.ping`으로 운영 확인.
- **롤백·장애 복구 절차**: `docs/deploy.md` 말미 G01~G05 절에 Render Redeploy·Vercel Promote·`/health/ready` 확인·키 교체 절차 — **실제 배포·계정 변경은 영우님 담당**.
- `docs/api.md`에 신규·변경 API 표, `.env.example`에 공개 데이터 env 추가.

## H01~H04 UI/UX 4폭 검수 — `docs/pm/qa/ui-4width-1222/`
- 4폭(320·390·768·1280) × 87확인 = **348/348 통과, 가로 넘침 0, 페이지 오류 0, 콘솔 오류 0, 깨진 한글 0, 폰트 로드 OK, 접근성 이름 누락 0**.
- 화면: 홈·등록·직접 입력·업로드·이용권 목록/상세·사건·맡긴 일·차용 목록/상세·환불 달력·기록·알림함·설정(웹 푸시 카드 포함)·`/lab`·기억·음성 대화·받은 소식·로그인·디자인. 상태: 빈 알림함·API 500 오류/다시 불러오기 복구·로딩. 인터랙션: 드롭다운(열림·ESC·초점 복귀·키보드 선택), 시트 모달(열림·ESC·초점 복귀·닫기 버튼).
- 발견해 고친 것: `/design` 320px 그리드 넘침, `.sj-table` 599px 이하 레이아웃, `/design` 예시 이름 "사용자 A"→"민지".
- 증빙: `verify.py` · `browser-log.json` · 스크린샷 96장 · `README.md`.

## 검증 요약
| 검사 | 결과 |
|---|---|
| 백엔드 `ruff check` / `ruff format --check` | 통과 (0 오류) |
| 백엔드 전체 pytest(비 PG) | **2,454 passed**, 114 skipped, 62 subtests — 실패 0 (신규 45건 포함) |
| 프런트 `npm run lint` | 0 오류 |
| 프런트 `npm test` | **77 passed** (신규 push 6건 포함) |
| 프런트 `npm run build` | 성공 (26 라우트) |
| 4폭 Playwright | 348/348 통과 |

## 남은 것 / 외부 권한
- 실제 Google OAuth·Gmail/Calendar/Drive 실계정 인증, 공공데이터포털 활용신청·키 발급(소비자원 URL·카카오 REST 키), VAPID 키 발급·실기기 푸시 수신, Render/Vercel 운영 배포와 PG 운영 연결(PG 테스트 실행)은 외부 권한·영우님 담당이다. 키를 넣으면 코드 변경 없이 `connected`로 바뀌고, 넣기 전에는 모든 상태가 연결 대기로 표시된다.
