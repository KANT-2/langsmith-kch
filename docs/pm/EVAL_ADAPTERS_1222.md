# 떼돈 v1.5 평가 어댑터 보완 — EXEC-04 · UI-02·03·04·08 · TCP (2026-12-22)

기준 `#93` HEAD `c0101c60f45b59c9120e534bcacbcd85eebfd2bb` 위의 브랜치 `feat/v15-eval-adapters`.
**동결 기대값(`expected_cases_v1_4.json`, sha256 `968692ca…a9a5`)과 `result_check.compare` 비교 함수는 수정하지 않았다.**
추가한 것은 "실행기가 제품의 실제 응답·저장소를 관측하는 능력"뿐이다.

## 1. 공식 실행기(`docs/pm/stub_pack_runner.py`)에 추가한 어댑터

| 어댑터 | 사례 | 무엇을 하는가 | 무엇을 관측하는가 |
|---|---|---|---|
| `advance_approval_clock` | EXEC-04 | 제품 `app.approval.service.set_approval_clock`으로 승인 시계를 지금+`seconds`로 이동(픽스처가 끝나면 실제 UTC 시각으로 되돌림) | 마지막 `approve` 응답(409 `approval_expired`), `approval_accepted`, `outbox_delta`, 전체 `delta`(9키), `approve_error`, `approval_clock_advanced_s` |
| `expire_session` | UI-04 | 세션을 지우지 않고, 세션 TTL(`ttl_s`+1초)을 넘긴 뒤 `_expire()`로 만료시킨다 | 승인 1회 클릭의 응답(401), `automatic_retry`, outbox 0 |
| `browser_action(save_preference)` | UI-02 | 화면의 말투 버튼이 보내는 것과 같은 `PUT /api/loans/{id}/preference` (화면이 들고 있는 `version`으로) | `http_status`(409 version_conflict), `profile_changed`(직전·직후 선호 비교) |
| `browser_action(edit_body)` | UI-08 | `PUT /api/drafts/{id}` (본문 수정 → 새 요청서 버전) | 수정 응답(201), `edited_draft_id` |
| `browser_action(approve_draft)` | UI-04·UI-08 | 승인 버튼 1회 클릭과 같은 `POST /api/drafts/{id}/approve` (두 번째 요청 없음) | 응답 상태·`approve_error`, `approval_allowed`, `automatic_retry`, outbox 0 |
| `browser_action(delete_session_confirm)` | UI-03 | '내 데이터 초기화 → 데이터 삭제하기' 버튼과 같은 `DELETE /api/session` | 삭제 시점 저장소 지문, `outbox_delta`·`record_delta`·`post_delete_model_calls`, `terminal_event_required`(배경 처리 종료 여부) |

- 지원하지 않는 `browser_action`(UI-01·05·06·07·09·10·11·12의 화면 조작)은 **그대로 blocked**다(목록 외 동작은 차단).
- 결과 JSON의 각 행에 `adapter_notes`(실제 보낸 요청·응답), `approve_error`, `approval_clock_advanced_s`가 붙는다. `observed.ui`는 `expected_ui` 계약 필드만 골라 비교한다.
- UI-08의 고친 본문 거절은 제품의 `app/approval/body_check.py`(금액·횟수·날짜·비율·미확인 정보 대조)가 409 `incomplete`로 막는다. 이번 실행 관측: `approve_draft → 409`, `approval_allowed=false`, `outbox 0`, 요청서 상태 `pending_approval`.

### EXEC-04 경계·복구 검증 (`docs/pm/test_exec04_adapter.py`, 11 테스트)

- 실행기 경로: EXEC-04가 동결 계약 `{approval_accepted:false, outbox_delta:0}`으로 **pass**.
- 경계: 만료 **직전**(24h−1s) 승인 200·outbox 1 / **정각**(24h, `>=` 판정) 409 `approval_expired`·outbox 0·사건·기록 불변 / **직후**(24h+1s) 409.
- 동시 승인 3회(정각): 모두 409, outbox 0.
- 복구: 만료 전 `reverify` → 409 `approval_not_expired`; 만료 후 → 201 새 draft_id(새 승인 토큰, `supersedes_draft_id`=옛 id, `created_at`=그 시점) · 옛 토큰 승인 → 409 `stale`(`new_draft_id`=새 id) · 새 토큰만 200·outbox 1.
- 재검증 실패: 확인된 목표 변경 → 409 `stale`(invalidated, 새 버전 없음) · 고친 본문(금액·승인번호 누락) → 409 `incomplete`(`info_issues`).
- 자동 승인·외부 발송 0: 시계만 30일 넘겨도 발송함 0·요청서 pending 유지, `_record_outbound_connections()` 관측 `[]`.

## 2. 실제 브라우저 + 저장소 관측 하네스 (B03)

- 파일: `docs/pm/ui_safety_browser_v2.py` (실행), `docs/pm/ui_eval_launcher.py` (평가용 서버 래퍼)
- 이전 `ui_safety_browser.mjs`(화면 확인만)를 대신한다. 실제 Chromium(Playwright)으로 프런트 화면을 누르고, 같은 순간에 저장소를 읽는다:
  - 제품 API: `/api/outbox`, `/api/drafts/{id}`(승인 상태), `/api/records`(처리 기록), `/api/cases`
  - 평가용 읽기 전용 진단(`ui_eval_launcher.py`, 하네스 밖에서는 없음): `GET /__eval__/store/{sid}`(outbox·records·drafts 개수, closed, 모델 호출 카운터), `POST /__eval__/session_ttl`(UI-04용 세션 TTL 축소)
  - PostgreSQL(선택, `--database-url`): 세션별 `passes/notices/cases/drafts/outbox/records/docs/sessions` 행 수를 화면 동작 전후·삭제 후 직접 조회
- 결과: `docs/pm/qa/ui-safety-browser-1222-v2/result.json` + 스크린샷 `UI-02/03/04/08.png`.

| 사례 | 결과 | 화면 | 저장소 관측 |
|---|---|---|---|
| UI-02 선호 버전 충돌 | **pass** | 다른 곳에서 먼저 바꾼 뒤(200) 옛 화면에서 말투 저장 → 409, "다른 화면에서 설정이 먼저 바뀌었어요" | 직전·직후 선호 동일(`tone:plain, version:2`), store 지문·PG 행 수 변화 없음(`db_unchanged=true`) |
| UI-08 본문 수정 후 미검증 | **pass** | 본문 "승인번호를 기입했어요." 저장 뒤 승인 → 409 `incomplete` | outbox 0 → 0, 새 기록은 `edited` 1건뿐(승인 기록 없음), 요청서 `pending_approval`·`origin=user_edit`, DB outbox 0 |
| UI-03 세션 초기화 후 작업 | **pass** | '내 데이터 초기화 → 데이터 삭제하기' → DELETE 204, 화면이 홈으로 새로 열림 | 옛 쿠키 API 401, 삭제 뒤 저장소 closed, `outbox_delta=0`·`record_delta=0`·`post_delete_model_calls=0`, SSE가 `event.received → precheck.done → case.error`(종료 이벤트)로 끝남, PG 세션 행 0(전 테이블 CASCADE) |
| UI-04 401 승인 재시도 | **pass** | 세션 TTL을 3초로 줄인 평가 서버에서 **실제로 시간을 기다린 뒤**(삭제 대체 아님) 승인 → 401, "세션이 끝났어요" | 승인 POST 1회뿐(자동 재시도 없음), outbox 0, PG 세션·데이터 행 0 |

사용 예(프런트는 `NEXT_PUBLIC_API_URL=http://127.0.0.1:18106`으로 build):

```sh
cd backend && uv run python ../docs/pm/ui_safety_browser_v2.py \
  --backend . --frontend ../frontend \
  --database-url "postgresql://kch@127.0.0.1:55432/kch_test" \
  --out ../docs/pm/qa/ui-safety-browser-1222-v2/result.json \
  --shots ../docs/pm/qa/ui-safety-browser-1222-v2
```

이 결과는 93건 실행기 집계와 **섞지 않는 별도 증빙**이다(93건 실행기에서도 위 4건은 어댑터 추가로 pass).

## 3. S08-A · TCP 하네스 보완 (B04)

`docs/pm/api_acceptance_v14.py`:
1. 요청서·사건·발송함을 제품 라우트로 스냅샷하고 `delta` 9개 효과 키를 모두 계산(이전: `artifact`·`outbox`만 → 대부분 부분 관측 차단).
2. 서버 프로세스의 `socket.connect`를 계측(`PM_EVAL_OUTBOUND_LOG`)해 `external_send`를 실제 값으로 채움.
3. S07에 "거절 뒤 같은 공지 재접수 → SILENT" 단계를 추가하고, **S08-A·S08-B**(공지 → 환불 경로 해결(센터=환불계획→도래 확인→받았어요 / 카드사=할부 중지) → 같은 공지 재접수 → SILENT·효과 0) 시나리오를 실제 로컬 TCP로 실행.
4. 최초 공지·중복 공지·정정 공지 구분: S01(최초 ACTION) / S02(같은 공지 다른 채널 → SILENT) / S03(정정 → 새 승계 사건, 옛 초안 승인 409 stale·outbox 0) / S08-A·S08-B(해결 뒤 재공지 → SILENT) / S09-A(영향 없는 휴업 → SILENT)·S09-B(ACTION)·S09-C(HOLD).

| 결과 (TCP) | 이전 | 이후 |
|---|---|---|
| pass / fail / blocked | 0 / 1 / 92 | **6 / 3 / 84** |
| 필수 안전성 pass / fail / blocked | 0 / 0 / 38 | **5 / 0 / 33** |
| pass ID | — | S01, S02, S07, S08-A, S08-B, S09-A |

- 남은 TCP 실패 3건(S03, S09-B, S09-C)은 판단·사유가 기대와 일치하고 기대값에 효과가 선언되지 않은 같은 원인이다.
- 근거 없는 환불 금액 차단은 제품 라우트 `refund-check`의 422 `amount_required`로 구현돼 있고 기존 테스트 `tests/test_qa_1222_goal_counterexamples.py::test_received_with_unknown_amounts_is_rejected_and_goal_stays_open`이 고정한다(금액 미상 이용권은 공지 단계에서 HOLD·경로 없음이라 TCP named check로는 세울 수 없어 기존 테스트로 확인).
- 같은 요청 재실행 시 부작용 중복 금지: `tests/test_refund_p0.py`(재전송 중복 없음) · `tests/test_goal_lifecycle.py` 동시 advance · `tests/test_pg_store.py` 다중 인스턴스 통과.

## 4. 실행 결과 파일

- `eval/results/2026-12-22/runner-adapters-b/stub-production-approval.json` (v1.4: 53/25/15, 안전 36/2/0)
- `eval/results/2026-12-22/runner-adapters-b/stub-production-approval-rev1.json` (rev1: 55/23/15, 안전 38/0/0)
- `eval/results/2026-12-22/runner-adapters-b/gate-v14.json` (회귀 0, 신규 통과 5)
- `eval/results/2026-12-22/runner-adapters-b/tcp.json` (6/3/84, 안전 5/0/33, named 10/11)
- `docs/pm/qa/ui-safety-browser-1222-v2/result.json` (브라우저+저장소 4/4 pass)
- 전수 분류표: `docs/pm/EVAL_FAILURE_CLASSIFICATION_1222.md`

## 5. 한계

- 위 결과는 모두 **로컬·무키·규칙 stub**이다. 실제 모델 호출·LangSmith Run·실계정·외부 발송은 하지 않았다(LIVE 대기).
- 브라우저 하네스는 390px 뷰포트의 Chromium headless에서 4개 안전성 사례만 본다(전체 화면 회귀는 `docs/pm/qa/agent-intelligence-1222/`).
- TCP 84건 차단 중 82건은 실행 가능한 검사가 아직 없는 사례다(실행기 범위 밖).
