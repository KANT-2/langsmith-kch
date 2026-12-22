# 제출 후보 점검 기록 (2026-12-21)

> **12/22 기준 안내:** 이 파일은 12/21 오전 점검 기록이에요. 제출 후보 RC9 최종 통합(PR #138, 코드 `5787e9e`)의 평가·시험 숫자와 실모델 실행 기록은 설명서 9쪽에 정리했어요. 정책 수준 실행기 CI 54 / 29 / 10(안전성 36 / 2 / 0), 엄격한 TCP 8 / 3 / 82(안전성 7 / 0 / 31), 백엔드 시험 3,032건 통과(CI), BM25 Hit@3 0.833이에요. 실모델 기록은 `docs/traces/S01_LIVE_1222.md`, `docs/pm/runs/1222/`에 있어요.

> **시점 안내 (12/21 밤 추가):** 아래 표와 설명은 **12/21 오전** `fix/data-submission-candidate`(main `d85cb51` 기준)를 점검한 기록이에요. 그 뒤 최종 후보 PR #79에는 Deep Agents 교차 검토 노드(공지 판단 흐름)와 H9 환불 확인·일부 환불 추적이 들어갔어요. 그래서 아래의 "Deep Agents 없음", "환불 추적 없음"은 지금 상태가 아니에요. 최신 결과는 설명서 9쪽과 `eval/README.md`를 봐 주세요. 최종 후보에서 다시 돌린 심사 장면은 S1~S6·S8·S9 8개 통과, S7(#36 보류)과 Deep Agents 실모델 실행(LIVE 보류)은 미실행이에요.

> 제출 마감: **2026-12-22(화) 20:00** (운영진 공지로 12/21에서 하루 연장, https://aifactory.space/task/9326/notice/272). 이 기록의 점검 시각은 12/21 오전입니다.

공모전 제출본을 심사 관점에서 점검한 결과입니다. **측정·실행한 것만** 적었고, 실행하지 못한 것은 미실행·차단으로 따로 표시했습니다.

- 제출 후보 브랜치: `fix/data-submission-candidate` (base: main `d85cb51`)
- 코드 변경 없음. 추가한 것은 심사 장면 실행 스크립트·테스트, README 현황·한계, 이 기록입니다
- 실행 환경: Windows 11, Python 3.12, **키 없음** (OpenAI·LangSmith), 임베딩 없음(BM25만), 근거 필수 승인(`allow_incomplete=False`), 발송은 모의 발송함만

## 1. 심사 장면 실행 결과

실행: `cd backend && uv run python -m scripts.submission_scenarios --out ../docs/submission/runs`
CI에서도 같은 장면을 `tests/test_submission_scenarios.py`로 다시 돌립니다.
결과 파일: [`runs/`](runs/) (커밋 SHA가 파일 이름에 들어 있음, 입력·판정·그래프 단계·처리 기록·인용 포함)

| 장면 | 입력 | 기대 | 실제 | 결과 |
|---|---|---|---|---|
| S1 정상 ACTION | 사용자 A(할부 중)에게 폐업 공지 | ACTION, 카드사·센터 요청서 2건, 원문 확인된 인용 | ACTION `closure_with_remaining`, 요청서 2건, 인용: 할부거래법 16조 ②·①3호·③ / 표준약관 9조 ① + 계약서 c7 | ✅ 통과 |
| S2 중복 → SILENT | 같은 공지 2번 | 두 번째 SILENT·요청서 0건, 첫 요청서 유지·승인 가능 | SILENT `duplicate_notice`, 요청서 0건, 첫 사건 대기 2건, 승인 200 | ✅ 통과 |
| S3 근거 부족 → HOLD | a) 코퍼스 없음 b) "문 닫는다는 얘기" 소문 | HOLD, 요청서 0건 | a) HOLD `citation_not_verified` 요청서 0건 · b) HOLD `classification_uncertain` | ✅ 통과 |
| S4 같은 공지, 다른 사용자 | A 할부 중 / B 할부 완납 / D 40회 모두 이용 | A: 카드사+센터 · B: 센터만 · D: SILENT | A: ACTION 2건 · B: ACTION 센터만 · D: SILENT | ✅ 통과 |
| S5 정정 후 옛 초안 승인 차단 | 폐업 공지 → 승계 정정 공지 → 옛 요청서 승인 | 409, 모의 발송 0건 | 정정 사건 HOLD(`correction_received`), 옛 요청서 409 `stale`, 발송 0건 | ✅ 통과 |
| S6 승인 중복 / 거절 | 센터 요청서 승인 2번, 카드사 요청서 거절 후 승인 시도 | 발송 1건 / 거절 0건 | 승인 200·200, 모의 발송 1건, 거절 200, 거절 후 승인 409, 기록 `mock_sent` 1건 | ✅ 통과 |
| S7 환불 수령 취소 후 잔액 복구 | — | (제출 범위일 때만) | 제출 후보에 환불 추적 기능 없음 (#36·#50 머지 전) | ⏸ 미실행 |
| DA Deep Agents 사용 | 폐업 공지 그래프 노드 확인 | 핵심 작업에서 도구 호출 trace | 공지 그래프에 Deep Agents 호출 없음. 차용 설명에만 연결, 키 없어 그 경로도 미실행 | ⛔ 차단 |

**모드 표시:** 모든 장면은 규칙 모드입니다. 처리 기록에 "공지 분류: closure (규칙 (AI 키 없음))", "Personal 미실행 (모델 키 없음)"이 그대로 남습니다. 실모델·LangSmith trace 링크는 없습니다.

## 2. 폐업 공지 흐름이 실제로 하는 일 (코드 기준)

`backend/app/graph/notice_graph.py` 노드 순서: precheck → classify → order → triage → contract → personal → rules_search → draft. 판정이 나면 바로 끝납니다.

S1의 실제 진행 단계: `event.received → precheck.done → contract.read → rules.search → verify.done → draft.ready → case.done`

| 요구 단계 | 구현 | 상태 |
|---|---|---|
| 폐업 공지 수신 | `POST /api/notices` | ✅ |
| 계약·기존 상태 조회 | contract 노드, 장부(중복·정정·대기 요청서) | ✅ |
| **Deep Agents 핵심 작업** | 없음 | ⛔ |
| 법령·계약 원문 확인 | 필수 조항표 → 원문 인용 → 인용 검증 | ✅ |
| ACTION/HOLD/SILENT | 그래프 판정 | ✅ |
| 요청서·확인 목록 | writer (키 없으면 규칙 문장) | ✅ 규칙 모드 |
| 승인·거절 | 승인 시 최신 공지·계약·인용 재확인 | ✅ |
| 처리 기록 | `GET /api/records` | ✅ |

### 근거는 어떻게 고르나

- 인용은 **경로별 필수 조항표**(`app/graph/evidence.py` `required_clauses`)에서 정합니다.
  - 카드사: 할부거래법 16조 ②·①3호·③
  - 센터: 업종별 환급 기준의 '사업자 책임 + 이용 시작 후' 행. 요가·필라테스는 체육시설업이 아니므로 표준약관 9조 ①
  - 승계·휴업: 내 계약서 조항
- **검색기(`app/rag`)는 확인용**입니다. 필수 조항이 검색 상위 8에 들었는지 기록만 합니다. S1 기록 예: "card_company: 검색 상위 8에 필수 조항 2/3 (놓침: installment_act:art16-p1)". 검색이 놓쳐도 인용은 표대로 붙습니다.
- 원문 일치·시행 시점·폐지·버전·숫자 변조는 `app/verify/citations.py`가 원문 파일로 다시 확인합니다. 승인 직전에도 한 번 더 확인합니다(인용 문장을 바꾸면 409 `incomplete`, `test_evidence_wiring.py`).
- 근거가 하나도 확인되지 않으면 HOLD `citation_not_verified`이고 요청서를 만들지 않습니다(S3-a).
- **"이 상황에 맞는 조항인가"는 코드가 판단하지 않습니다.** 필수 조항표를 만든 사람의 판단입니다.

## 3. 열린 PR 점검 (2026-12-21 11시 기준, 직접 확인)

| PR | base → head | 변경 | 최신 CI | 판단 |
|---|---|---|---|---|
| #36 S17 회차별 환불 추적 | main@db2acfd → `12a9967` (draft) | 162파일 +18,980 | backend·frontend 통과. 단 현재 main과 **충돌** | **보류.** 수령 취소·잔액·회차 재계산이 가장 완성도 높음(환불 테스트 241 passed). 다만 옛 main 기준이고 #50과 `schemas/refund.py`·`schemas/event.py`·기한 점검이 겹쳐, 함께 넣으면 같은 환불 건을 이중으로 물을 위험 |
| #49 사업자 상태·선결제 기한·알림 정책 | main@d85cb51 → `12ddc65` | 26파일 +2,421 | **backend 실패** (1752 passed, 1 failed) | 원인 확인·수정 PR 제안 (아래) |
| #50 H9 환불 예정일 경과·쿨다운 | main@d85cb51 → `e6836c4` | 41파일 +3,903 | **backend 실패** (1782 passed, 1 failed) | 원인 확인·수정 PR 제안. 머지는 팀 리뷰 후 권장 |
| #51 Wave 1 계정·이용권 등록·기억 | main@d85cb51 → `8358a46` | 35파일 +4,638 | 통과 | P0 흐름과 무관. 팀 판단 |
| #52 Wave 2 스케줄러·Deep Agents 메인 | main@d85cb51 → **`8358a46` (#51과 같은 head)** | #51과 동일 | #51과 같은 실행 | **설명과 코드 불일치.** 설명의 `agents/main_agent.py`·`app/scheduler/`는 head에 없고 fetch한 어떤 브랜치에도 없음. 중복 통합 금지 |

### #49 CI 실패

- 실패 테스트: `test_bizstatus_wiring.py::test_scan_discards_lookup_after_business_changes` (`assert 1 == 0`)
- 원인: 메모리 저장소 `get_pass`는 저장된 객체 자체를 돌려줍니다. 조회 중 사업자번호가 제자리에서 바뀌면 `p.business`와 `current.business`가 같은 객체라서 `!=` 비교가 늘 거짓이 되고, 바뀐 이용권에 사건이 만들어집니다.
- 수정: 조회 전에 `p.business.model_copy(deep=True)`로 복사해 두고, 그 복사본과 비교합니다(`backend/app/bizstatus/scan.py`).
- 결과:
  - 수정 전: 해당 파일 20 passed / 1 failed.
  - 수정 후: 21 passed. 전체 1695 passed, 57 skipped. 1 failed는 아래 Windows 전용 문제입니다.
  - 브랜치 `fix/data-pr49-bizstatus-snapshot` (`9dce328`).

### #50 CI 실패

- 실패 테스트: `test_schemas.py::test_committed_json_schemas_are_up_to_date` (`RefundCheck`)
- 원인: `RefundCheck`에 `partial` 상태와 `snoozed_until`을 추가했는데 `docs/schemas/RefundCheck.schema.json`을 다시 만들지 않았습니다.
- 수정: `python -m app.schemas.export` 결과만 반영했고, 코드 변경은 없습니다.
- 결과:
  - 수정 전: 29 passed / 1 failed.
  - 수정 후: 30 passed. 전체 1725 passed, 57 skipped. 1 failed는 Windows 전용 문제입니다.
  - 브랜치 `fix/data-pr50-refundcheck-schema` (`92aae27`).
- 리뷰에서 함께 볼 것:
  - `partial` 상태는 사용자 응답 값에 없어서 도달할 수 없습니다.
  - 3일 미루기에는 테스트가 없습니다.
  - #50의 `bizstatus/scan.py`는 #49보다 오래된 판이라 두 PR이 같은 파일에서 갈라져 있습니다.

### Windows에서만 실패하는 테스트 (main 포함)

- `test_store_interface.py::test_pending_drafts_and_successors[memory]`
- 원인: 연달아 만든 사건의 `created_at`이 Windows 시계 해상도에서 같은 값이 되어 `max`가 첫 사건을 고릅니다.
- CI(Linux)에서는 통과합니다. 제출 흐름에 영향은 없지만, 같은 시각 사건 정렬이 불안정할 수 있다는 기록으로 남깁니다.

## 4. 정정·기한·수령 (#36 vs #50 비교 요약)

| 항목 | #50 | #36 |
|---|---|---|
| 기준 데이터 | `RefundCheck` 1건/사건: 예정일·상태만. 금액·수령액·회차 없음 | `OwnerLedger` → `RefundPromise`: 금액·기한·조건 버전·수령 목록 |
| 중복 점검 | 사용자·이용권·사건·예정일·계약버전 키, 같은 날 두 번 0건 (테스트 있음) | 사용자·환불·기한·조건버전 키 + 한 주기 1회 질문 + Idempotency-Key (테스트 있음) |
| 잘못된 수령 취소 | 기능 없음 | `POST .../receipts/{rid}/reverse`, 잔액·회차 재계산 (테스트 있음) |
| 기한 지나도 미확인 | D+1에 알림함 N28 1번, 무응답이면 다시 묻지 않음, 미루기 3일(테스트 없음) | D+1 ACTION 한 주기 1번, 알림함 미연결 |
| 실제 문자·전화·달력 | 없음 (앱 내 기록·알림만) | 없음. 화면 문구 "다음 날 여쭤볼게요"는 스케줄러가 없어 과장 소지 |
| 자동 실행 | 없음 (점검 API 수동 호출) | 없음 |

**제안:**
- 오늘 제출 후보에는 둘 다 넣지 않습니다(S7 미실행).
- 환불 추적을 꼭 보여 줘야 하면 #50을 수정 PR과 함께 팀 리뷰 후 넣습니다. "금액·수령 취소·회차는 범위 밖, 기한 점검은 수동 호출"이라고 표기합니다.
- #36은 제출 후 #50과 스키마를 하나로 합쳐 다시 설계합니다.

## 5. 남은 한계

- **Deep Agents:** 폐업 공지 흐름에 없습니다. 심사 요구("Deep Agents 실제 핵심 작업")와 맞지 않습니다. 오늘 추가하더라도 키가 없어 실모델 검증은 불가능합니다
- **실모델·LangSmith:** 미검증입니다. trace 링크가 없습니다
- **Dense·Hybrid:** 미측정입니다. BM25 Hit@3는 0.760(25문항, PR #31, 머지 전)입니다
- **3분 영상·설명서:** 이 브랜치에서 만들지 않았습니다. 영상과 설명서는 이 기록의 커밋 SHA를 가리켜야 합니다
- **제출 금지 표현:** 법률 판단 확정, 증빙 원본 저장, 실제 알림 발송
