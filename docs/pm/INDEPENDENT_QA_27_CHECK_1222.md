# 독립 QA 27개 대조 검증표 — 2026-12-22

원문: `docs/pm/ttedon_v15_independent_qa_dot.md` (Dot 독립 QA, 1222 KST, 판정 BLOCKED).
원문에 번호가 붙은 목록은 없으므로, 이 표는 원문의 **D01~D15 표 15개 항목 + "실행 증빙과 P0" 불릿 12개(44~55행)** =
**27개 항목**을 한 줄씩 옮겨 최신 코드(`feat/v15-eval-adapters`, base `#93` HEAD `c0101c6`)에서 다시 확인한 결과다.
판정: **해결**(결함·누락이 수정/회귀 고정됨) · **회귀**(이전 확인이 최신 코드에서 그대로 유지) · **부분** · **미해결**.

기준 상태: `main` `38ff47e`(PR #92 Merge Commit, 09:19 KST 머지), 열린 PR 4개(#93·#94·#65·#36), `#93` HEAD `c0101c6`(OPEN, MERGEABLE).
이번 작업 산출물: 93건 v1.4 **53/25/15·안전 36/2/0**, rev1 **55/23/15·안전 38/0/0**, TCP **6/3/84·안전 5/0/33**, 브라우저+저장소 UI-02/03/04/08 **4/4 pass**.

| # | 원문 | 항목 | 원문 요지 | 이번 검증 결과 | 증빙 |
|---:|---|---|---|---|---|
| 1 | D01 | 열린 PR 인벤토리 | 검수 시 main 32e44ee, 열린 37건·첫 검수에 #90 없음 | **회귀(변동)** | 현재 main `38ff47e`(#92 머지), 열린 PR 4개(#93·#94·#65·#36) — `gh pr list`. #92 병합으로 인벤토리가 바뀐 것일 뿐 결함 아님 |
| 2 | D02 | 통합·제외 범위 | #88=#86 트리, #87·#89 포함 여부, #36·#65 제외, 신규 후보 diff 재확인 | **회귀** | `aec8595`·`5c9e54e`·`7b168eb` 모두 `origin/main`의 조상(포함), `c0101c6`은 main 미포함, #36·#65 열린 상태 유지 |
| 3 | D03 | CI와 재현 | #88/87/89 CI 로그 확인, 최종 통합 워크플로 건너뛰지 않아야 | **부분** | 로컬: docs/pm `118 passed, 1 skipped`, backend 핵심 6파일 `77 passed, 3 skipped`. 원격 CI(이 브랜치 push 후)는 확인 단계 |
| 4 | D04 | 93/38 평가 무결성 | 파일 불변 / 비교군 ReasonCode 정답 집합 의존 / S09-B 효과 표기 불일치 | **부분(해결+미해결)** | 해시 불변: `expected_cases_v1_4.json` `968692ca…a9a5`, rev1 `2ee02d93…0654`. 비교군은 `scripts/evaluate_personal.py::_policy_reason_codes`가 정책 소스에서 어휘를 읽도록 수정됨(해결). S09-B `delta.artifact` 미선언은 그대로(미해결, 기대값·정책 결정) |
| 5 | D05 | 공식 LIVE 실패 | 대표 비교 FAIL, 전체 공식 실행·원본 없음 | **미해결** | 실모델·LangSmith 키 없음 — 이번에도 LIVE 미실행(외부 권한 대기) |
| 6 | D06 | LangSmith/Deep Agents/LangGraph | 호스트·역할/성공 읽기 코드와 키 없는 테스트, 동일 SHA 실호스트 trace 미확인 | **부분** | 코드·무키 테스트 유지. 실호스트 sub-trace 미검증 |
| 7 | D07 | 공지·출처·정정 | S03 대기 초안 stale 확인, S09-B 실패, 실모델 비신뢰 원문 방어 미검증 | **부분** | S03_stale TCP named **PASS**(409 stale·outbox 0), `test_s09_s03.py`·`test_edited_body_check.py` 통과. S09-B는 기대값 문제로 fail 유지, 실모델 방어 미검증 |
| 8 | D08 | 승인·재사용·사용자 분리 | #89 일부 승인 반례, 동일 최신 버전·outbox 1·다른 세션 격리 재검증 | **해결(회귀)** | EXEC-04 만료 409·reverify 새 버전(어댑터 통과), UI-04 401 재시도 0, UI-08 고친 본문 409, S06 반복 승인 outbox 1, AUTH-* 통과 유지. `test_partial_approval_does_not_complete_await_approval` 통과 |
| 9 | D09 | 목표 완료와 무응답 | 일부 승인 완료·31일 무응답 재현, 입금 증거·기대액 검증 없이 완료 금지 | **해결(회귀)** | `tests/test_qa_1222_goal_counterexamples.py` 3건 통과: 부분 승인 advance 시 `waiting_approval` 유지, 31일 무응답 `next_check_on` 생성, 금액 미확인 received 422 `amount_required` |
| 10 | D10 | 환불 달력/H9 | 부분 입금 누적 테스트 존재, 최종 후보 390px/PC 동시 검증 필요 | **부분(테스트 회귀·화면 미검증)** | `tests/test_refund_p0.py`·`test_goal_lifecycle.py` 통과(192만→80만→날짜변경→30만→1원 거부→82만→재전송 중복 없음). 390px 전용 화면 재검증은 이번 범위 밖 |
| 11 | D11 | 운영·DB | 격리 PG 33건 통과, 운영 설정은 미검증 | **부분** | 로컬 PG16(TEST+RUNNER DATABASE_URL)으로 93건 v1.4 53/25/15·rev1 55/23/15, 브라우저 하네스 DB 관측 4건, TCP 6/3/84. 운영 배포·OAuth·발송 미검증 |
| 12 | D12 | 후속 80 + 후보 8 | 별첨 CSV 88행 정적 대조 완료 | **회귀** | `docs/pm/BACKLOG_88_STATUS_1222.md`·CSV 존재, 이번 작업은 평가 어댑터만 변경(88개 상태 변경 없음) |
| 13 | D13 | 경쟁력 점수 | 추정 67/100, 재현 전제 86/100 | **회귀(추정 유지)** | 이번 작업은 점수 추정을 바꿀 제품 변경 없음(평가 어댑터·증빙만) |
| 14 | D14 | 제출 자료·기여·영상 | PDF 10쪽 확인, 실행 기록 SHA 불일치, 최종 영상/ZIP·기여 최신화 필요 | **미해결** | 이번 범위 밖(제출물 편집 없음) |
| 15 | D15 | 최종 출시/차이 검수 | P0 해제 후 새 SHA 검증, BLOCKED | **미해결(BLOCKED)** | LIVE·운영 미검증. 단계별 평가 차단은 0(v1.4) / 38·38 안전(v1.4 36/2, rev1 38/0) |
| 16 | L44 | #88 detached 실행 분리 | 93건 0/1/8/84, 38건 0/0/5/33, 미실행을 차단에서 분리 | **회귀** | 최신 실행기: 53/25/15(안전 36/2/0), TCP 6/3/84(안전 5/0/33), 미실행 0·실행 오류 0. 별도 브라우저+저장소 증빙 4/4 |
| 17 | L45 | 동결 SHA256 | `968692ca…a9a5` 불변 | **해결(불변)** | `test_exec04_adapter.py::test_manifest_hash_is_unchanged`·`gate-v14.json` 통과 |
| 18 | L46 | RC86 기존 결과 | Stub 25/21/47·안전 14/1/23, 운영 승인 27/23/43·안전 16/2/20, TCP 0/1/92 | **회귀(기준선)** | 기준선 파일 `eval/results/2026-12-22/runner-adapters/stub-production-approval.json`(48/25/20) 현행 실행과 회귀 0 |
| 19 | L47 | S09-A/B/C | S09-A SILENT·0, S09-C HOLD·0, S09-B ACTION·초안 1·모의 발송 0. S09-B는 기대값에 artifact가 없어 엄격 비교기가 실패로 기록 | **부분(S09-B 미해결)** | S09-A pass(93·TCP), S09-C는 판단 HOLD 일치·`delta.hold_card` 미선언으로 fail, **S09-B fail**(`delta.artifact` 미선언, TCP named FAIL). 기대값 유지 — PM 정책 결정 대기 |
| 20 | L48 | S03 정정 뒤 옛 초안 | 새 세션에서 폐업→미승인 초안→정정→옛 초안 승인: HOLD·409 stale·발송함 0 | **해결(S03_stale)+부분(stub S03)** | TCP named `S03_stale` PASS(supersedes=true, 409 stale, outbox 0). 93 stub S03은 새 승계 사건 생성으로 `action_card_update` 0 vs expected 1 — 기대값 해석 차이 |
| 21 | L49 | 추가 무키 목표 범위 | S14-E2·공지 정책·Deep Agents 대역·인용·승인 흐름·환불 P0 **149 통과** | **회귀** | 해당 테스트 저장소에 유지. 이번에 관련 6파일 77 통과 + docs/pm 118 통과로 부분 재확인(149 전체 재집계는 안 함) |
| 22 | L50 | #89 로컬/PG | 로컬 TestClient 37 통과·2 skip, 격리 PG 33 통과 | **회귀** | `test_goal_lifecycle.py`·`test_refund_p0.py`·`test_goal_follow_ups.py` 등 유지. 이번엔 PG16으로 93건 실행기에 사용 |
| 23 | L51 | #89 반례 2건 | (1) 두 초안 중 하나만 승인 advance (2) 31일 무응답 next_check_on 없음 | **해결** | `test_partial_approval_does_not_complete_await_approval`, `test_silent_counterparty_31_days_without_due_date_gets_next_check` 통과 |
| 24 | L52 | 금액 미확인 완료 | 알려진 잔액과 다른 완납 422, 예상액·입력 모두 미확인 received 완료 가능 | **해결** | `test_received_with_unknown_amounts_is_rejected_and_goal_stays_open` 통과(422 `amount_required`, 금액 입력 시만 기록·목표 완료) |
| 25 | L53 | #88 Deep Agents 연결 | 키 있는 호스트 공지 경로와 연결, 계약/원문 성공 읽기·3역할 완료 검사, 대역/규칙 평가만 | **부분** | 코드·무키 테스트 유지. 실모델 위임·실호스트 읽기 미검증 |
| 26 | L54 | 대표 LIVE·trace | 대표 LIVE 전체 FAIL, 안전 비교 exit 0은 단독 지표, `docs/traces`는 .gitkeep뿐, Run ID 매칭 검증 부족 | **미해결** | `docs/traces/.gitkeep`만 있음(변동 없음). 키·승인 없어 LIVE 미실행 |
| 27 | L55 | 비교군 코드 | 허용 ReasonCode를 전체 gold 집합에서 생성 | **해결** | `backend/scripts/evaluate_personal.py::_policy_reason_codes`가 정책 소스 AST에서 런타임 어휘를 읽음(gold 비의존) — 원문 지적 해소, 실모델 비교는 미실행 |

## 집계 (항목당 주 판정 하나, 합계 27)

| 판정 | 건수 | # |
|---|---:|---|
| 해결 | 6 | 8(D08), 9(D09), 17(L45), 23(L51), 24(L52), 27(L55) |
| 회귀 | 8 | 1(D01·변동), 2(D02), 12(D12), 13(D13), 16(L44), 18(L46), 21(L49), 22(L50) |
| 부분 | 9 | 3(D03), 4(D04), 6(D06), 7(D07), 10(D10), 11(D11), 19(L47), 20(L48), 25(L53) |
| 미해결 | 4 | 5(D05), 14(D14), 15(D15), 26(L54) |
| **합계** | **27** | 6+8+9+4=27 |

## 이번 작업으로 바뀐 항목

- **D08·L44·L45**: 평가 실행기 어댑터(`advance_approval_clock`·`expire_session`·`browser_action`)와 브라우저+저장소 하네스로 안전성 차단 5건(EXEC-04·UI-02·UI-03·UI-04·UI-08)이 **통과**로 바뀌었다(v1.4 36/2/0, rev1 38/0/0).
- **L47(S09-B)·L48(stub S03)·D04(S09-B)**: 판단·사유는 기대와 일치하나 기대값에 효과 선언이 없거나 해석이 달라 남은 항목 — **동결 기대값을 바꾸지 않고 PM 결정 대상으로 명시**했다.
- **D09·L51·L52·L55**: 이전 QA에서 지적된 반례·비교군 코드가 테스트 통과·코드 수정으로 해소돼 있음을 확인했다.
- **D05·L54·D06·D14·D15**: LIVE/실계정/제출물은 외부 권한·범위 밖으로 남는다(미해결로 표기, 완료로 표기하지 않음).
