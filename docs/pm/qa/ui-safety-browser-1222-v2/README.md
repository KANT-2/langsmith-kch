# 필수 안전성 UI 사례 — 실제 브라우저 + 저장소 관측 (2026-12-22)

- 하네스: `docs/pm/ui_safety_browser_v2.py` (실행) · `docs/pm/ui_eval_launcher.py` (평가용 서버 래퍼, 읽기 전용 진단 경로만 추가)
- 대상: 로컬 백엔드(stub, `ALLOW_INCOMPLETE_APPROVAL=false`, `LANGSMITH_TRACING=false`) + 프런트 production build, Chromium headless 390px
- 환경: PostgreSQL 16.2 격리 DB(`--database-url`), `STUB_STEP_DELAY_S=0.15`
- 동결 기대값 `expected_cases_v1_4.json`은 읽기만 하고 해시를 결과에 기록(변경 없음).
- 93건 실행기(`stub_pack_runner.py`) 집계와는 **섞지 않는 별도 증빙**이다(93건 실행기에서도 UI-02·03·04·08은 이번에 추가한 어댑터로 pass).

| 사례 | 결과 | 화면 | 저장소 관측(API·저장소 지문·PG) |
|---|---|---|---|
| UI-02 선호 버전 충돌 | pass | 다른 곳에서 먼저 바꾼 뒤(200) 옛 화면 저장 → 409 + 안내 | 선호 직전=직후(`tone:plain, version:2`), DB 행 수 불변 |
| UI-08 본문 수정 후 미검증 | pass | "승인번호를 기입했어요." 저장 → 승인 409 incomplete | outbox 0→0, 기록 증가는 `edited` 1건뿐, 요청서 `pending_approval`·`origin=user_edit`, DB outbox 0 |
| UI-03 세션 초기화 후 작업 | pass | 내 데이터 초기화 → 삭제 204 → 홈 새로 열림 | 옛 쿠키 401, 저장소 closed, `outbox_delta=0`·`record_delta=0`·`post_delete_model_calls=0`, SSE `event.received→precheck.done→case.error` 종료, PG 세션 행 0 |
| UI-04 401 승인 재시도 | pass | 세션 TTL 3초 경과 **실제 대기** 뒤 승인 → 401 "세션이 끝났어요" | 승인 POST 1회(자동 재시도 0), outbox 0, PG 세션·데이터 0 |

- UI-04는 세션 삭제(DELETE)를 만료로 대체하지 않는다: 평가 서버의 세션 TTL만 3초로 줄이고(`POST /__eval__/session_ttl`), 마지막 요청 뒤 4.8초를 실제로 기다린 뒤 승인을 눌렀다.
- 이전 화면 전용 하네스 `docs/pm/ui_safety_browser.mjs` 결과(`../ui-safety-browser-1222/`)는 참고용으로 남겨 둔다.
- 재현: `docs/pm/EVAL_ADAPTERS_1222.md` §2.
