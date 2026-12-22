# 독립 QA 27개 재검수표 (#103 + 여름님 검수 반영) — 2026-12-22

원문: `docs/pm/ttedon_v15_independent_qa_dot.md` (Dot 독립 QA, 1222 KST, 판정 BLOCKED). 이전 기준표: `docs/pm/INDEPENDENT_QA_27_CHECK_1222.md`(#96 `c0101c6` 기준).
원문에 번호가 붙은 목록은 없으므로, 이 표는 원문의 **D01~D15 표 15개 항목 + "실행 증빙과 P0" 불릿 12개(44~55행)** =
**27개 항목**을 한 줄씩 옮겨 **#103 `feat/v15-rc-final`(`110aedd`) + 이번 수정 브랜치 `feat/v15-yeoreum-audit-fixes`** 기준으로 2026-12-22 다시 확인한 결과다.
판정: **해결**(결함·누락이 수정/회귀 고정됨) · **회귀**(이전 확인이 최신 코드에서 그대로 유지) · **부분** · **미해결**.

기준 상태: `main` `38ff47e`, 열린 PR 17개(#36·#65·#93~#107, 모두 Draft), `#103` HEAD `110aedd`(base `feat/v15-rc-final`), 이번 작업 브랜치 `feat/v15-yeoreum-audit-fixes`.
이번 재검수 산출물(로컬 PG16, TEST+RUNNER DB): 93건 v1.4 **54 통과 / 29 실패 / 10 차단**·안전 **36/2/0**, rev1 **56/27/10**·안전 **38/0/0**, 회귀 게이트 0(**동결 해시 `968692ca…a9a5` 불변**), TCP **8/3/82**·안전 **7/0/31**·named **12/12**, RAG BM25 Hit@3 **0.800**(차용 0.812, dev 0.900/holdout 0.600). 브라우저+저장소 UI-02/03/04/08 **4/4 pass**(#103 기준 유지).

| # | 원문 | 항목 | 원문 요지 | 이번 검증 결과 | 증빙 |
|---:|---|---|---|---|---|
| 1 | D01 | 열린 PR 인벤토리 | 검수 시 main 32e44ee, 열린 37건·첫 검수에 #90 없음 | **회귀(변동)** | 현재 main `38ff47e`, 열린 PR 17개(#36·#65·#93~#107, 모두 Draft, `gh pr list`) — #103·#104·#105~#107 추가로 인벤토리 변동, 결함 아님 |
| 2 | D02 | 통합·제외 범위 | #88=#86 트리, #87·#89 포함 여부, #36·#65 제외, 신규 후보 diff 재확인 | **회귀** | 브랜치 기준 `feat/v15-rc-final` `110aedd`(#103) 위에 이번 수정만 추가. #36·#65 열린 Draft 유지, main `38ff47e` 미병합(이번 작업은 push·Draft PR만) |
| 3 | D03 | CI와 재현 | #88/87/89 CI 로그 확인, 최종 통합 워크플로 건너뛰지 않아야 | **해결** | 로컬: `ruff check`·`ruff format --check` 통과, docs/pm `121 passed, 1 skipped`(18 subtests), backend `--ignore=tests/pg` 2653 통과(PG16; half1 `test_personal_entry` 2건은 단독 통과하는 순서 의존 실패로 분리 기록). 원격: 이 브랜치 `CI` **success**·`PM manifest and unit checks` **success**(run 50957952631 / 50957952655) |
| 4 | D04 | 93/38 평가 무결성 | 파일 불변 / 비교군 ReasonCode 정답 집합 의존 / S09-B 효과 표기 불일치 | **부분(해결+미해결)** | 해시 불변: v1.4 `968692ca…a9a5`, rev1 `2ee02d93…0654`(gate `regressions: []`). 비교군 ReasonCode 수정 유지(해결). S09-B `delta.artifact` 미선언 유지 + 이번에 시드가 풀린 S10·S12-interest·QUALITY-04·S15-B3b가 같은 `delta.hold_card` 미선언으로 실패(미해결·동결 기대값 정책 결정) |
| 5 | D05 | 공식 LIVE 실패 | 대표 비교 FAIL, 전체 공식 실행·원본 없음 | **미해결** | 실모델·LangSmith 키 없음 — 이번에도 LIVE 미실행(외부 권한 대기) |
| 6 | D06 | LangSmith/Deep Agents/LangGraph | 호스트·역할/성공 읽기 코드와 키 없는 테스트, 동일 SHA 실호스트 trace 미확인 | **부분** | 코드·무키 테스트 유지. 실호스트 sub-trace 미검증 |
| 7 | D07 | 공지·출처·정정 | S03 대기 초안 stale 확인, S09-B 실패, 실모델 비신뢰 원문 방어 미검증 | **부분** | TCP named `S03_stale`·`S09-B`·`S09-C` 모두 **PASS**(12/12, S09-B named 기대를 계약대로 artifact 1로 고침). 행렬에선 S09-B(`delta.artifact`)·S09-C(`delta.hold_card`)·S03이 동결 기대값 미선언/해석차로 fail 유지. `law_api` 조문 시행일 기반 eflaw 재조회 보완(미래 판본 차단·사본 대체 유지)·회귀 테스트 추가. 실모델 방어는 미검증 |
| 8 | D08 | 승인·재사용·사용자 분리 | #89 일부 승인 반례, 동일 최신 버전·outbox 1·다른 세션 격리 재검증 | **해결(회귀)** | EXEC-04·UI-02/03/04/08 어댑터 통과 유지. **TCP에 S06(승인 3회 outbox 1, 통과)과 S05-D(전회 이용 완료 SILENT, 통과) 추가**로 TCP 안전 7/0/31. 첫 요청서 승인 전 재요청 409 `no_sent_draft`에 `pending_draft_id`·`next_action` 안내 추가 + 회귀 테스트 2건. `test_partial_approval_does_not_complete_await_approval` 통과 |
| 9 | D09 | 목표 완료와 무응답 | 일부 승인 완료·31일 무응답 재현, 입금 증거·기대액 검증 없이 완료 금지 | **해결(회귀)** | `tests/test_qa_1222_goal_counterexamples.py` 3건 통과: 부분 승인 advance 시 `waiting_approval` 유지, 31일 무응답 `next_check_on` 생성, 금액 미확인 received 422 `amount_required` |
| 10 | D10 | 환불 달력/H9 | 부분 입금 누적 테스트 존재, 최종 후보 390px/PC 동시 검증 필요 | **부분(테스트 회귀·화면 미검증)** | 기존 통과 유지 + A12/A13이 행동 ID가 아닌 화면 묶음 코드임을 상수화·테스트(`test_refund_followup_codes.py`)·API 문서에 명시, 재요청 409 UX 보강. 390px 전용 화면 재검증은 이번 범위 밖 |
| 11 | D11 | 운영·DB | 격리 PG 33건 통과, 운영 설정은 미검증 | **부분** | 로컬 PG16으로 93건 v1.4 54/29/10·안전 36/2/0, rev1 56/27/10·안전 38/0/0, TCP 8/3/82·안전 7/0/31, 브라우저 하네스 4/4. 운영 배포·OAuth·발송 미검증 |
| 12 | D12 | 후속 80 + 후보 8 | 별첨 CSV 88행 정적 대조 완료 | **회귀** | `docs/pm/BACKLOG_88_STATUS_1222.md`·CSV 존재, 이번 작업은 평가 어댑터만 변경(88개 상태 변경 없음) |
| 13 | D13 | 경쟁력 점수 | 추정 67/100, 재현 전제 86/100 | **회귀(추정 유지)** | 이번 수정은 검색 질의 확장(BM25 Hit@3 0.667→0.800)·법령 API·시드/어댑터·분쟁해결기준 원문 보완으로, 점수 추정을 새로 산정하지 않음 |
| 14 | D14 | 제출 자료·기여·영상 | PDF 10쪽 확인, 실행 기록 SHA 불일치, 최종 영상/ZIP·기여 최신화 필요 | **미해결** | 이번 범위 밖(제출물 편집 없음) |
| 15 | D15 | 최종 출시/차이 검수 | P0 해제 후 새 SHA 검증, BLOCKED | **미해결(BLOCKED)** | LIVE·운영 미검증. 실행 오류 0, 안전 v1.4 36/2·rev1 38/0 유지, 차단 v1.4 15→10 |
| 16 | L44 | #88 detached 실행 분리 | 93건 0/1/8/84, 38건 0/0/5/33, 미실행을 차단에서 분리 | **회귀** | 최신 실행기: v1.4 54/29/10(안전 36/2/0), rev1 56/27/10(안전 38/0/0), TCP 8/3/82(안전 7/0/31), 미실행 0·실행 오류 0. 차단 15→10(S15-B3a 통과, S10·S12-interest·QUALITY-04·S15-B3b는 실행 가능해짐→기대값 미선언으로 fail). 별도 브라우저+저장소 증빙 4/4 |
| 17 | L45 | 동결 SHA256 | `968692ca…a9a5` 불변 | **해결(불변)** | `test_exec04_adapter.py::test_manifest_hash_is_unchanged`·`gate-v14.json` 통과 |
| 18 | L46 | RC86 기존 결과 | Stub 25/21/47·안전 14/1/23, 운영 승인 27/23/43·안전 16/2/20, TCP 0/1/92 | **회귀(기준선)** | 기준선 파일 `eval/results/2026-12-22/runner-adapters/stub-production-approval.json`(48/25/20) 대비 `regression_gate.py` **regressions: []**(신규 통과 6건: EXEC-04·S15-B3a·UI-02/03/04/08) |
| 19 | L47 | S09-A/B/C | S09-A SILENT·0, S09-C HOLD·0, S09-B ACTION·초안 1·모의 발송 0. S09-B는 기대값에 artifact가 없어 엄격 비교기가 실패로 기록 | **부분(S09-B·C 미해결)** | S09-A pass(93·TCP), S09-B/C는 판단·사유 일치하나 `delta.artifact`·`delta.hold_card` 미선언으로 행렬 fail(S09-B/C TCP named는 수정 후 PASS). 동결 기대값 유지 — PM 정책 결정 대기 |
| 20 | L48 | S03 정정 뒤 옛 초안 | 새 세션에서 폐업→미승인 초안→정정→옛 초안 승인: HOLD·409 stale·발송함 0 | **해결(S03_stale)+부분(stub S03)** | TCP named `S03_stale` PASS 유지(supersedes=true, 409 stale, outbox 0). 93 stub S03은 새 승계 사건 생성으로 `action_card_update` 0 vs expected 1 — 기대값 해석 차이 |
| 21 | L49 | 추가 무키 목표 범위 | S14-E2·공지 정책·Deep Agents 대역·인용·승인 흐름·환불 P0 **149 통과** | **회귀** | 해당 테스트 저장소에 유지. 이번 수정 관련 회귀 테스트 추가 후 backend 2653 통과(PG16)·docs/pm 121 통과·RAG 50 통과(전체 149 재집계는 안 함) |
| 22 | L50 | #89 로컬/PG | 로컬 TestClient 37 통과·2 skip, 격리 PG 33 통과 | **회귀** | `test_goal_lifecycle.py`·`test_refund_p0.py`·`test_goal_follow_ups.py` 등 유지. 이번에도 PG16을 93건 실행기·TCP(TEST+RUNNER DB)에 사용 |
| 23 | L51 | #89 반례 2건 | (1) 두 초안 중 하나만 승인 advance (2) 31일 무응답 next_check_on 없음 | **해결** | `test_partial_approval_does_not_complete_await_approval`, `test_silent_counterparty_31_days_without_due_date_gets_next_check` 통과 |
| 24 | L52 | 금액 미확인 완료 | 알려진 잔액과 다른 완납 422, 예상액·입력 모두 미확인 received 완료 가능 | **해결** | `test_received_with_unknown_amounts_is_rejected_and_goal_stays_open` 통과(422 `amount_required`, 금액 입력 시만 기록·목표 완료) |
| 25 | L53 | #88 Deep Agents 연결 | 키 있는 호스트 공지 경로와 연결, 계약/원문 성공 읽기·3역할 완료 검사, 대역/규칙 평가만 | **부분** | 코드·무키 테스트 유지. `law_api` 조문 시행일 기반 eflaw 재조회 회귀 테스트 3건 추가(실호스트 trace는 미검증) |
| 26 | L54 | 대표 LIVE·trace | 대표 LIVE 전체 FAIL, 안전 비교 exit 0은 단독 지표, `docs/traces`는 .gitkeep뿐, Run ID 매칭 검증 부족 | **미해결** | `docs/traces/.gitkeep`만 있음(변동 없음). 키·승인 없어 LIVE 미실행 |
| 27 | L55 | 비교군 코드 | 허용 ReasonCode를 전체 gold 집합에서 생성 | **해결** | `backend/scripts/evaluate_personal.py::_policy_reason_codes`가 정책 소스 AST에서 런타임 어휘를 읽음(gold 비의존) — 원문 지적 해소, 실모델 비교는 미실행 |

## 집계 (항목당 주 판정 하나, 합계 27)

| 판정 | 건수 | # |
|---|---:|---|
| 해결 | 7 | 3(D03), 8(D08), 9(D09), 17(L45), 23(L51), 24(L52), 27(L55) |
| 회귀 | 8 | 1(D01·변동), 2(D02), 12(D12), 13(D13), 16(L44), 18(L46), 21(L49), 22(L50) |
| 부분 | 8 | 4(D04), 6(D06), 7(D07), 10(D10), 11(D11), 19(L47), 20(L48), 25(L53) |
| 미해결 | 4 | 5(D05), 14(D14), 15(D15), 26(L54) |
| **합계** | **27** | 7+8+8+4=27 |

## #103 + 이번 검수 수정으로 바뀐 항목

- **시드/어댑터(S15-B3a·S15-B3b·S10·S12-interest·QUALITY-04)**: `add_agreement`·기호 `loan_id` 연결과 `matching_uncertain` 제품 처리, pending_review 픽스처 직접 시드로 차단 5건이 풀렸다. S15-B3a는 **통과**(v1.4·rev1 통과 +1), S10·S12-interest·QUALITY-04·S15-B3b는 판단·사유가 기대와 일치하고 남은 불일치는 동결 `expected_delta`에 `hold_card`가 없는 것뿐(**정책 결정 대기**).
- **TCP**: S05-D(전회 이용 완료)·S06(승인 반복) 관측을 추가해 **8 통과 / 3 실패 / 82 차단**, 안전 **7/0/31**, named **12/12**. 실패 3건(S03·S09-B·S09-C)은 동결 기대값 미선언/해석차다.
- **검색(RAG)**: dev에서만 확인한 일상어→법령 용어 BM25 질의 확장으로 차용 검색 미스 7건 중 dev 4건(RQ-L01/08/09/14)이 rank 1로 해결됐다. holdout 3건(RQ-L07/10/13)은 손대지 않았고 수치 변화 없음. 전체 BM25 Hit@3 0.667→**0.800**, 차용 0.562→**0.812**.
- **법령/데이터**: `law_api`가 법령 머리 시행일이 아니라 조문별 시행일(조문시행일자)이 기준일 뒤일 때도 `eflaw` 시행일 목록에서 기준일 시행 판본을 재조회하도록 수정(미래 판본 차단·기준일 유효 사본 대체 유지, 회귀 3건). 분쟁해결기준 `art8` 누락(레저용역업·할인회원권업)과 `art7`·`art9` `ㆍ` 표기를 원문 PDF 101~102쪽에 맞춰 보완했다.
- **A12/재요청 409 UX**: A12/A13은 화면 묶음 코드(행동 ID 아님, 단계 식별자는 `kind`)로 상수화·문서·테스트 고정. 첫 요청서 승인 전 재요청 409에 `pending_draft_id`·`next_action`(approve_draft/prepare_draft) 안내를 추가했다.
- **남은 것**: LIVE/실계정(D05·L54·D14·D15), 실호스트 trace(D06·L53), 390px 화면(D10), 동결 기대값 미선언 5건(S03·S09-B·S09-C·S10·S12-interest·QUALITY-04·S15-B3b — 일부 중첩) 등은 그대로 미해결/정책 결정으로 남는다.

---

## RC3 최종 통합 후보 재평가 (feat/v15-rc3-unified, 2026-12-22)

기준: RC3 = `#105`(`dbaf70e`) 위에 `#104`(`935eec9b`) · `#106`(`10508c5d`) · `docs/v15-env-example`(`8e7b87e`) · `#108`(`bb51d13`) · `#109`(`5f18c62`) Merge commit + `#101 /api/award` ↔ `#104 /api/v15` 단일화(`app/v15` canonical + award 어댑터). 원격 CI 4/4와 최종 SHA·PR은 `/workspace/downloads/v15-rc3-unified-final-report.md`에 기록한다.

| 구분 | RC3 확인 |
|---|---|
| 동결 해시 | v1.4 `968692ca…a9a5` 불변 · rev1 `2ee02d93…0654` 불변 |
| 평가(로컬, TEST_DATABASE_URL 없음) | v1.4 53/29/11 · 안전 35/2/1(EXEC-02 `blocked`: 로컬 PG 서버 미설치) · rev1 55/27/11 · 안전 37/0/1 · TCP 8/3/82(#108 저장값과 동일) |
| 평가(#108 PG16 저장값) | v1.4 54/29/10 · 안전 36/2/0 · rev1 56/27/10 · 안전 38/0/0 · regression gate `regressions: []` — RC3 로컬과 행 차이는 EXEC-02 1건뿐(**환경 문제**). 최종 PG16 재실행은 원격 CI `final-integration`·`backend` PG 서비스로 확인 |
| blocked → fail 전환 4건 | QUALITY-04·S10·S12-interest·S15-B3b — 모두 `delta.hold_card: unexpected effect` 하나. 판단·사유는 기대와 일치하고 동결 `expected_delta`에 `hold_card` 미선언(**정책 차이**·동결 기대값 변경 금지 원칙 유지, PM 정책 결정 대기) |
| blocked → pass | EXEC-04·S15-B3a·UI-02·UI-03·UI-04·UI-08 (신규 통과 6건 유지) |
| RAG BM25 Hit@3 | 재현 0.800 / MRR 0.678 / 차용 0.812 (#108 이전 0.667·차용 0.562, dev 0.700→0.900·holdout 0.600 유지) |
| law_api | `tests/test_law_api.py` 10 passed (조문 시행일 기준 유효 판본 재조회·미래 판본 차단) |
| 승인 안전성 | `#106` 반영: `test_v15_safety_approval_boundary.py` xfail 2건 제거 후 일반 회귀 통과, `test_approval_reverify_guards.py` 52건 통과 |
| 브라우저 스모크 | Playwright: 계약서 PDF 등록 → 이용권 상세(기한·계약 검토) → 공지→사건 · 환불 예정일·부분 수령 30만 원 → 환불 달력 → 처리 기록 결과 리포트 → 월간 PDF(56KB, `%PDF`) · console/page 오류 0 |
| 음성 35개 | PASS 25 / BLOCKED 10(실기기) / FAIL 0 — `#109` 반영 후 `test_voice*.py` 121 passed. 실기기 절차는 `voice-35-device-checklist.md` |
| 여전히 남음 | LIVE·실계정(D05·L54), 실호스트 trace(D06·L53), 390px 실기기(D10), 승인 만료 재검증 버튼 UI(§15.2 #3), 동결 기대값 미선언 정책 결정, 음성 실기기 BLOCKED 10, `#107`은 merge 시 `frontend/lib/api.ts` 1줄 충돌(문구)만 |

- RC3에서 27개 항목의 주 판정 변동은 없다. D03·D11의 PG16 수치는 #108 저장 결과와 RC3 원격 CI로 확인하고, D04의 blocked→fail 4건은 정책 차이로 분류한다. D05·D14·D15·L54는 그대로 미해결(BLOCKED)이다. `#107`은 이 통합에 넣지 않았다(별도 UX PR, 무충돌 아님 — 위 1줄 충돌).
