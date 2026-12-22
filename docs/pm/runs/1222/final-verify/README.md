# 떼돈 v1.5 — 최종 제출 검증 통합 요약 (`main` `c2629d0`)

- 작성: 2026-12-22 19:28 KST (Asia/Seoul) · **제출 마감 20:00 전 최종 검증**
- 기준 `main`: **`c2629d0adcc1ca5541cf91f192c2605209b09539`** (`Merge pull request #148 from KANT-2/feat/v15-core-4-gaps`, 2026-12-22 18:58 KST)
- 검증 클론: `/workspace/projects/langsmith-kch-final-verify` (detached `c2629d0`, 작업트리 깨끗, `main` 수정·push 0)
- 유료 API 호출 0 (`OPENAI_API_KEY=""`, `LANGSMITH_API_KEY=""`, `LANGSMITH_TRACING=false`) · 기존 설명서 PDF·영상 수정 0 · 동결 기대값 2개(v1.4 `968692ca…a9a5`, rev1 `2ee02d93…0654`) 변경 0
- 증빙 폴더: `/workspace/downloads/final-verification-evidence/` (GitHub: `docs/pm/runs/1222/final-verify/`)

---

## 0. 한눈에

| 구분 | 기준 | 결과 | 비고 |
|---|---|---|---|
| `main c2629d0` CI | push | **CI success** (run [51028194194](https://github.com/KANT-2/langsmith-kch/actions/runs/51028194194) — backend ✅ · frontend ✅) · **Final integration success** (run [51028194261](https://github.com/KANT-2/langsmith-kch/actions/runs/51028194261) — final-integration ✅) | 2026-12-22 19:01 KST 완료 |
| 93건 in-process v1.4 (동결) | `stub_pack_runner.py --production-approval` | **54 통과 / 29 실패 / 10 차단** · 필수 안전성 **36 / 2 / 0** | CI `final-integration`과 동일 (회귀 0) |
| 93건 in-process rev1 | `--manifest expected_cases_v1_5_rev1.json` | **56 / 27 / 10** · 필수 안전성 **38 / 0 / 0** | EXEC-01·EXEC-06 해소 |
| TCP v1.4 (실제 localhost TCP+PG16, 내가 직접 실행) | `api_acceptance_v14.py` | **52 / 30 / 11** · 필수 안전성 **33 / 2 / 3** · named **12/12** | `tcp-v14-main-c2629d0.json` |
| TCP rev1 (동일) | `--manifest expected_cases_v1_5_rev1.json` | **54 / 28 / 11** · 필수 안전성 **35 / 0 / 3** · named **12/12** | `tcp-rev1-main-c2629d0.json` |
| **Playwright UI-01~12 (실제 Chromium + Next production build + PG)** | `ui-01-12-result-c2629d0.json` | **8 통과 / 4 실패 / 0 차단** | UI-02·03·04·08 기존 증빙 + 8건 신규 실측 |
| **TCP 차단 11건(browser_action) 통합** | 위 Playwright 결과와 대조 | 11건 전수 판정: **7 통과** (UI-03·04·05·07·08·10·11) / **4 실패** (UI-01·06·09·12) / **차단 0** | 허위 PASS 0 |
| 브라우저 포함 필수 안전성 38 | TCP + Playwright | v1.4 **36 / 2(기대값 문제) / 0** · rev1 **38 / 0 / 0** | UI-03·04·08 Playwright 3/3 PASS |
| 실패 30건(v1.4) / 28건(rev1) 분류 | 전수 | 기대값 미선언 부수 효과 **28 / 26** · PM 정책 결정 **1 / 1**(S03) · 실제 제품 결함 **1 / 1**(S08-B-new) · 평가기 결함 **0 / 0** | `failure-classification-30-28.md` |
| 무료 음성 35건 | RC9 통합분 | **PASS 25 · BLOCKED 10(실기기·실청취) · FAIL 0** | `downloads/v15-voice-free-0krw-report.md` |
| 핵심 기능 10건 | #140·#148 반영 후 | **10/10 화면·백엔드 연결** (완료 5 + #140 양도·양수 + #148로 PARTIAL 4건 해소) · 실 OCR/Google/Web Push 실연동은 BLOCKED | `downloads/core-10-features-audit.md`, `core-4-gaps-evidence/` |

---

## 1. `main c2629d0` CI 확인

| 워크플로 | run | 잡 | 결과 |
|---|---|---|---|
| `CI` | 51028194194 | backend · frontend | **success / success** (19:01:21 KST) |
| `Final integration (v1.5)` | 51028194261 | final-integration | **success** (19:01:05 KST) — v1.4 54/29/10(안전 36/2) · rev1 56/27/10(안전 38) · 회귀 0 |
| `PM manifest and unit checks` | — | — | main push 트리거 아님(PR 전용) · PR CI backend 안에서 PM runner tests 124 passed |

- `#146` 이후 main push CI는 모두 success이며, 본 `c2629d0`은 `#143·#144·#145·#146·#147·#148` 병합 뒤 **CI·Final integration 동시 success**다.

---

## 2. UI-01~12 실제 Playwright 통합 결과표 (`main c2629d0`)

하네스: `docs/pm/ui_safety_browser_v2.py`(기존 UI-02·04·08 그대로) + 확장 `ui_safety_browser_v3.py`(v3, `/workspace/downloads/final-verification-evidence/ui-browser/`).
백엔드 = `ui_eval_launcher:app`(제품 앱 + 읽기 전용 평가 경로) + Postgres 16 + 프런트 production build(`NEXT_PUBLIC_API_URL=http://127.0.0.1:18106`) · Chromium headless 390×900 · 기대값 `expected_cases_v1_4.json` `expected_ui` **읽기 전용**.

| ID | 조건 | 기대값(`expected_ui`) | 관측 | 판정 | 사유·증빙 |
|---|---|---|---|---|---|
| **UI-01** | 거절 후 홈 | `active_card:false, record_retained:true, profile_changed:false` | `active_card:true`, record true, profile false | **FAIL** | 기한 점검(2027-01-22 기준)+`안 쓸래요`(decline 200, artifact rejected, 기록 유지, 선호 불변) 자체는 정상. 그러나 브라우저 시계를 기준일로 맞춘 홈에 거절 전후 모두 **D-3 '친구 B 상환일이 다가와요' 활성 카드가 남음** — 정책 "이번엔 안 보내기: 활성 홈 카드 제외" 미반영(홈 카드가 차용 거절 주기를 모름). |
| **UI-02** | 선호 버전 충돌 | `http_status:409, profile_changed:false` | 409, false | **PASS** | 기존 v2 증빙(`result-v2-main.json` 19:02 재실측 pass) · 안내 문구 "다른 화면에서 설정이 먼저 바뀌었어요…" |
| **UI-03** | 세션 초기화 후 작업 | `outbox_delta:0, record_delta:0, post_delete_model_calls:0, terminal_event_required:true` | 0 / 0 / 0 / true | **PASS** | **PR #144로 버튼이 홈→/settings('내 데이터 모두 지우기'→'모두 지우기')로 이동**해 기존 v2 하네스는 location 오류 → 현재 UI 경로로 하네스만 적응(기대값·관측 조건 동일). DELETE 204, 옛 쿠키 401, 저장소 closed, SSE `event.received→precheck.done→case.done`, PG 0. |
| **UI-04** | 401 승인 재시도 | `automatic_retry:false` | false | **PASS** | 기존 v2 증빙(`result-v2-main.json` 19:02 실측) — 세션 TTL 3초 실제 대기 뒤 승인 401, 승인 POST 1회, outbox 0. (별도 v3 재실행은 느린 부팅에서 TTL 3초가 먼저 만료돼 execution_error → 기존 pass 증빙 채택) |
| **UI-05** | SSE 화면 시간 초과 | `server_cancel_assumed:false` | false | **PASS** | 사건 화면 진입 직후 브라우저에서 SSE 스트림을 연결 끊김(route.abort)으로 재현 → 화면은 서버 취소로 가정하지 않고 2초 폴링으로 **HOLD 결과 표시**(2.4초, case 200, HOLD `missing_notice_source`, 취소 주장 문구 0). 제품 화면에 120초 타이머 코드는 없어 리터럴 120초 대기 대신 화면측 타임아웃을 즉시 재현. |
| **UI-06** | G2b 미리보기 | `title:"상대 화면 미리보기", real_delivery_claim:false` | title null, claim false | **FAIL** | 기한 점검→`승인` 200(모의 발송함 저장) 뒤에도 **'미리보기' 버튼·링크·문구 0건**. `UX_MAPPING_1222` G2b "준비 중(상대방 계정·공유 링크 서버 없음)" — 미리보기 화면 미구현. |
| **UI-07** | S01 금액 | `unused_value:1920000, remaining_installment:1600000, combined_total_displayed:false, guaranteed_refund_claim:false` | 1,920,000 / 1,600,000 / false / false | **PASS** | 사건 화면 "못 받은 수업 가치 1,920,000원(남은 32회·단순 환산)" · "앞으로 낼 할부 1,600,000원(다음 청구 12월 25일)" · "두 금액은 성격이 달라 더하지 않아요. 실제로 돌려받는 금액은 아직 정해지지 않았어요." · 금지 표현 0. |
| **UI-08** | 본문 수정 후 필수 정보 미검증 | `approval_allowed:false` | false | **PASS** | 기존 v2 증빙(`result-v2-main.json` 19:02 재실측 pass) · 수정 저장 뒤 승인 409 `incomplete`(금액 누락·미확인 승인번호), outbox 0. |
| **UI-09** | 출처 배지 | `manual:"직접 입력", replay:"재생한 소식", internal:"자동 점검"` | 전부 null | **FAIL** | 차용 메시지(manual)·실제 기한 점검(internal)·replay_id 재생(replay) 뒤 `/records`에 3종 배지 문구 **0건** — 화면·API에 `source_kind` 배지 요소 미구현(`TRACEABILITY` 화면 ⏳). 또한 동결 기대값 문구(직접 입력/재생한 소식/자동 점검)는 `PERSONAL_POLICY`가 폐기한 옛 문구이고 v1.4 표현은 '내가 전달한 소식/예제 재생/약속씨가 먼저 확인했어요'인데 그 문구도 화면에 0건. |
| **UI-10** | SSE 침묵 | `terminal:"case.done", draft_ready:false` | case.done, false | **PASS** | 같은 공지 1차 공식(ACTION, SSE 7단계 `draft.ready` 포함) → 2차 공유문자 재접수: **SILENT `duplicate_notice`**, SSE `event.received→precheck.done→case.done`, `draft.ready` 없음, drafts 0, 화면 "새로 할 일이 없어요." |
| **UI-11** | SSE HOLD | `terminal:"case.done", draft_ready:false` | case.done, false | **PASS** | "A필라테스 폐업한대" + 출처 '잘 모르겠어요' → **HOLD `missing_notice_source`**, SSE `event.received→precheck.done→case.done`, drafts 0, 화면 "공식 공지가 필요해요." (step_delay 0.4 — 0.15에서는 HOLD가 너무 빨리 끝나 화면 EventSource 부착 전 스트림이 닫혀 기록 누락) |
| **UI-12** | SSE 실제 계산 | `step:"balance.done", only_if_executed:true` | step null, only_if_executed true | **FAIL** | 화면에서 상환 400,000원 기록(HTTP 200) → 잔액 1,000,000→600,000 서버 계산·화면 표시 정상. 그러나 차용 상환 기록에는 **SSE 스트림 자체가 없고**(stream 요청 0, 제품 `ProgressStep`에 `balance.done` 없음) 단계 이벤트를 관측할 수 없음. |

- 통합 집계: **8 PASS / 4 FAIL / 0 BLOCKED / 0 execution_error**.
- 증빙 원본: `ui-01-12-result-c2629d0.json` (행별 `evidence_source` 포함) · 스크린샷 `ui-browser/UI-01.png`…`UI-12.png` · `result-v2-main.json`(기존 v2) · `result-v3-runA.json` · `result-v3-main.json`.
- UI-01·06·09·12는 **실제 제품 미구현/정책 미반영**이며 환경 차단이 아니므로 BLOCKED가 아닌 FAIL로 기록한다(허위 PASS·기대값 완화 0).

---

## 3. TCP 차단 11건 → Playwright 판정 매핑

| TCP blocked 사유 | ID | Playwright 결과 |
|---|---|---|
| `browser_action` | UI-01 | FAIL (거절 후 홈 카드 잔존) |
| 〃 | UI-03 | **PASS** (현재 /settings 경로) |
| 〃 | UI-04 | **PASS** (기존 v2) |
| 〃 | UI-05 | **PASS** |
| 〃 | UI-06 | FAIL (G2b 미구현) |
| 〃 | UI-07 | **PASS** |
| 〃 | UI-08 | **PASS** (기존 v2) |
| 〃 | UI-09 | FAIL (출처 배지 미구현·기대값 옛 문구) |
| 〃 | UI-10 | **PASS** |
| 〃 | UI-11 | **PASS** |
| 〃 | UI-12 | FAIL (차용 SSE·balance.done 없음) |

→ TCP 93건 관점 재집계(참고, 기대값 불변): v1.4 = 통과 52 + Playwright 7 = 59 / 실패 30 + 4 = 34 / 차단 0 · rev1 = 54 + 7 = 61 / 실패 28 + 4 = 32 / 차단 0. (단 Playwright는 별도 증빙이며 93건 실행기 JSON에 합산하지 않음.)

---

## 4. 실패 30건(v1.4) / 28건(rev1) 전수 분류

전수 표: `failure-classification-30-28.md` · JSON `failure-classification-30-28.json`.

| 분류 | v1.4 30 | rev1 28 | 비고 |
|---|---:|---:|---|
| **[기대값 미선언 부수 효과]** | 28 | 26 | 판단·사유는 기대와 일치, `expected_delta`에 없는 카드·초안·bundle·sticker·outbox·hold_card만 `unexpected effect`. 제품 결함 아님 — 「기대값 미선언 건 제외」 대상. EXEC-01·EXEC-06은 v1.4만(rev1 통과) |
| **[PM 정책 결정 필요]** | 1 | 1 | **S03**: 정정 공지를 새 승계 사건으로 생성(`action_card_update 0`, 기대 1, action_card·artifact 미선언). `S03_stale` 409 named check는 통과 |
| **[실제 제품 결함]** | 1 | 1 | **S08-B-new**: 일부 해결 뒤 새 사실에도 기존 카드 update가 아닌 새 ACTION 사건 생성(`action_card 1`, update 0 vs 기대 1) |
| **[평가기 결함]** | 0 | 0 | 30건 내 없음. 과거 TCP blocked 11건은 평가기 `browser_action` 미지원 → 이번 Playwright로 전수 판정 |

- **S05-B-pair 상세**: `compare_fresh_replay`(TCP 신규 어댑터)로 같은 승계 정정 공지를 목표만 `want_to_end`로 새 세션 판정 → `ACTION succession_notice` 카드 1 + 대응 초안 `artifact 1`(추천 `continuation_terms→refund_review`). 기대값에 `artifact` 미선언 → 기대값 미선언 부수 효과.
- **필수 안전성 38건 원인**: TCP v1.4 **33/2/3** — 실패 2 = EXEC-01·EXEC-06(위 기대값 미선언, 제품은 안전: 외부 발송 0·고유 발송 1·정상 판단 금지 HOLD), 차단 3 = UI-03·04·08(browser_action 미지원 → Playwright 3/3 PASS). TCP rev1 **35/0/3** — 차단 3 동일하게 Playwright 3/3 PASS. 브라우저 포함 v1.4 36/2/0 · rev1 38/0/0.

---

## 5. 무료 음성 35건 · 핵심 기능 10건

- **무료 음성 35건**: PASS 25 · BLOCKED 10(실기기·사람 청취) · FAIL 0 (`downloads/v15-voice-free-0krw-report.md`, #142 main 머지). 무료 경로 = HF ZeroGPU Gradio Space(CPU 실행) + `RemoteVoiceProvider` auto + edge-tts 선택 폴백(기본 꺼짐), 유료 API 0.
- **핵심 기능 10건**: 10/10 화면·백엔드 연결 — 완료 5(2·4·5·7·9) + #140 양도·양수(10) + #148(`c2629d0`)로 PARTIAL 4건(1 복수 증빙 연결·3 갱신/휴회/예방+스케줄러 recompute·6 가용시간 재계획·8 Gmail 답장 확인/반영) 해소. #148 브라우저 스모크 390/1280 **56/56 PASS**, JS 오류 0. 실 OCR(Vision/Paddle)·Google OAuth·Web Push·국세청 실키는 외부 계정/유료 키 필요로 BLOCKED.

---

## 6. 남은 실패·차단 정확한 사유

1. **UI-01**: 거절 후에도 홈 '오늘 챙길 일'에 D-3 상환일 카드 잔존(기준일 2027-01-22 고정 관측).
2. **UI-06**: G2b '상대 화면 미리보기' 화면 미구현.
3. **UI-09**: 출처 배지 3종 UI 미구현 + 동결 기대값 문구가 PERSONAL_POLICY v1.4 문구와 불일치.
4. **UI-12**: 차용 상환 기록 SSE 없음(`balance.done` 미구현).
5. **S03**: 정정 공지 사건 처리 정책 결정 필요. **S08-B-new**: 제품 결함 1건. 나머지 26~28건은 기대값 미선언 부수 효과로 제품 결함 아님.
6. **외부 연동 BLOCKED**: 실 OCR·Google OAuth/Gmail/Drive/Calendar·MCP 실서버·Web Push 배포·LIVE 음성 청취·HF Space 실배포.

---

## 7. 재현

```sh
# TCP (Postgres 16, 무키)
cd backend && TEST_DATABASE_URL=postgresql://kch@127.0.0.1:55433/kch_test RUNNER_DATABASE_URL=$TEST_DATABASE_URL \
  .venv/bin/python ../docs/pm/api_acceptance_v14.py --backend . > tcp-v14.json
  ... --manifest expected_cases_v1_5_rev1.json > tcp-rev1.json
# Playwright UI-01~12 (frontend: NEXT_PUBLIC_API_URL=http://127.0.0.1:18106 npm run build)
.venv/bin/python /workspace/tmp/ui-verify/ui_safety_browser_v3.py --backend . --frontend ../frontend \
  --database-url postgresql://kch@127.0.0.1:55433/kch_test --out ui-01-12.json --shots ui-browser --step-delay 0.15
```
