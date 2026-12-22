# 수상 전략 핵심 흐름 P0-02~07 — 구현·연결 지도 (2026-12-22)

브랜치 `feat/v15-award-20-flows` · 기준 `feature/v15-agent-intelligence-rc2` `c0101c6` + #95(`a4876b2`)의 **실제 PDF 생성기**만 재사용.
기존 엔진은 새로 만들지 않고 호출·연결만 합니다. 외부 발송·결제·금액 이동·유료 모델 호출 없음.

## 재사용한 것 (중복 개발 금지)

| 기존 자산 | 어디에 썼나 |
|---|---|
| `app/p0b/ocr_guard.get_pass_clauses`·`mask_pii`·`mask_deep` | 조항 원문(쪽 포함) 읽기, 답변 본문·리포트 마스킹 |
| `app/verify/citations.validate_citations` + `data/sources` | P0-02 법령·표준약관 인용의 기준일 시행 여부·원문 대조 |
| `app/p0b/recovery.dispute_routes` | P0-02 분쟁 경로(할부 항변·1372 등) |
| `app/p0b/prevention.predict_pace`·`usage_logs` | P0-04 이용 속도·소진 곤란 감지 |
| `app/tasks/insights.cross_priorities` | P0-04 이용권 우선순위(별도 판단 엔진 없음) |
| `app/connectors/calendar`·`tokens` | P0-04 Calendar 읽기(실제 Google·시험 대역·미연결 구분) |
| `app/p0b/goal_tools.build_ics` | P0-04 ICS 초안(캘린더 쓰기 없음) |
| `app/passes/refund_check`·`app/api/refunds.prepare_re_request` | P0-05 기준 금액·예정일, P0-07 수령·미회수 금액, 추가 요청서 초안 |
| `app/tasks/lifecycle`(목표·단계·재계획)·`app/api/goals` | 민지 E2E 여정, P0-07 수행 이력 |
| `app/p0b/impact.ai_observed` | P0-07 AI가 실제 한 일(저장 기록 카운터) |
| `app/reports/pdf.py`(fpdf2 + 번들 NanumGothic, #95) | P0-07 월간 결과 리포트 PDF(`ResultPdf(ReportPdf)` 상속) |

> #95의 PDF 생성기는 `backend/app/reports/{pdf.py,fonts/*}`, `p0b.goal_tools`의 export 문서 구조(`build_export`),
> `api/p0b.py`의 `format=pdf` 분기, `frontend/components/goal-tools.tsx` 버튼을 `a4876b2`에서 그대로 가져와 재사용했습니다
> (원본 #95는 수정·push·병합하지 않음). `backend/pyproject.toml`에 `fpdf2`, dev `pypdf`가 들어옵니다.

## 흐름별 요약

| 흐름 | 코드 | API | 화면 | 저장 문서 | 테스트 |
|---|---|---|---|---|---|
| P0-02 놓친 권리·불리한 조건 | `app/award/legal.py` · `contract_terms.py` | `GET /api/award/passes/{id}/contract-review` | `components/contract-review.tsx`(이용권 상세) | 저장 없음(읽기 전용) | `tests/test_award_contract_terms.py` 6건 |
| P0-03 실행 가능한 마지막 날짜 | `app/award/deadlines.py` | `GET /api/award/passes/{id}/deadlines` · `GET .../deadline-impact` | `components/action-deadlines.tsx`(이용권 상세) | 저장 없음(기존 계약·환불 확인·목표·알림 재사용) | `tests/test_award_deadlines.py` 4건 |
| P0-04 여러 이용권 통합 최적화 | `app/award/portfolio.py` | `GET /api/award/pass-portfolio` | `components/pass-portfolio.tsx`(내 약속 목록) | 저장 없음(ICS는 클라이언트 다운로드) | `tests/test_award_portfolio.py` 3건 |
| P0-05 실제 답변 기반 후속 관리 | `app/award/replies.py` | `POST/GET /api/award/gmail/links` · `POST/GET .../replies` · `POST .../replies/{id}/prepare-request` | `components/reply-followups.tsx`(맡긴 일 화면) | `award_gmail_link` · `award_gmail_reply` | `tests/test_award_replies.py` 5건 |
| P0-06 결과 기반 개인화 | `app/award/feedback.py` | `POST/GET /api/award/feedback` · `GET/PUT /api/award/personalization` · `GET /api/award/passes/{id}/recommendations` | `components/recommendation-feedback.tsx`(이용권 상세) | `award_feedback` · `award_personalization` | `tests/test_award_feedback.py` 4건 |
| P0-07 돈을 지킨 결과 리포트 | `app/award/result_report.py`(+`app/reports/pdf.py`) | `GET /api/award/result-report?month=&format=json\|pdf` | `components/result-report-card.tsx`(처리 기록) | 저장 없음(기존 기록 집계) | `tests/test_award_result_report.py` 6건 |
| 조건부 18~20 | `app/award/scope.py` | `GET /api/award/conditional-scope` · `GET /api/award/passes/{id}/transfer-review` | `components/conditional-scope-card.tsx`(`/lab`) | 저장 없음 | `tests/test_award_scope.py` 2건 |
| 민지 E2E | (전체 연결) | API 전체 | 위 컴포넌트 | 실제 세션 저장소(메모리/PG) | `tests/test_award_e2e_minji.py` 1건(+PG 1건, `TEST_DATABASE_URL` 있을 때) |

모든 화면 표시 도우미는 `frontend/lib/award.ts`(+`award.test.ts` 5건).

## 이 환경에서 검증하지 못한 것 (미검증으로 명시)

- **실제 Gmail OAuth 계정 연결·수신 읽기**: google OAuth 클라이언트 키·계정이 없어 실제 Gmail API로 답변을 가져오는 경로는 실행하지 않았습니다. P0-05는 (1) 세션 저장소의 `award_gmail_link`/`award_gmail_reply` 계약과 규칙 분석·비교, (2) 기존 Google 연결 토큰이 만료돼 재인증이 필요할 때 409 `reauth_required`로 막는 방어, (3) 답변 본문 붙여넣기 API로 코드·테스트 검증을 마쳤습니다. 실제 계정 읽기를 붙이면 기존 `POST /api/connectors/gmail/sync`(`app/connectors/gmail.py`)처럼 `_access_token`으로 받은 메시지를 `POST /api/award/gmail/replies`에 넣는 얇은 연결만 남습니다.
- 실제 Google Calendar 일정 읽기: 연결 키가 없어 `not_connected` 경로만 실제 실행했고, `google_calendar` 충돌 판단은 `portfolio.optimize`에 실제 모양의 일정을 넣어 단위 테스트로만 확인했습니다(시험 대역 `stub_not_real`은 충돌 판단에 쓰지 않음).
- PostgreSQL 저장: `TEST_DATABASE_URL`이 없는 환경이라 민지 E2E의 PG 매개변수는 skip되었습니다(메모리 저장소로 통과). PG에서는 같은 `Store` 문서 인터페이스(`put_doc`/`get_doc`/`list_docs`)만 사용합니다.

## 안전·정직 원칙 (테스트로 고정)

1. **권리 성립 단정 금지** — P0-02 `installment_defense.claimable`은 `null`; 모든 불리한 조건에 `uncertainty`와 `disclaimer`. 법령 근거는 기준일(as_of)에 시행 중인 조문만 쓰고 `basis_not_in_force`로 분리(`verified:false`).
2. **기한 추측 금지** — 계약서에 없거나 기준 날짜가 다른 기한은 `date:null, status:"unconfirmed"`.
3. **Calendar 구분** — `google_calendar`만 충돌 판단에 사용. `stub_not_real`은 실제 일정이 아님을 표시하고 쓰지 않음. ICS는 `draft_only:true, written_to_calendar:false`.
4. **답변은 제안만** — P0-05는 `applied_to_refund_check:false, auto_sent:false`. 추가 요청서는 기존 `prepare_re_request`로 `pending_approval` 초안만 만들고, 보내려면 사용자가 직접 승인.
5. **피드백은 사실 판단 불변** — P0-06은 추천 문구·순서에만 적용(`facts_unchanged:true`). 개인화를 끄면 추천에 반영하지 않으며 기억은 기존 `/api/memories`로 수정·삭제.
6. **금액 분할** — P0-07 `confirmed_received`(사용자 확인 환불 수령액) · `confirmed_repayments`(증빙 확인 상환액) · `remaining_unrecovered`(환불 미회수액) · `loan_receivables`(빌려준 돈 잔액) · `potential_prevention`(`monetary_value:null`)을 서로 합치지 않음. `expected_unconfirmed`(단순 환산액)는 합계 제외. 모의 발송함은 실제 발송 아님.
7. **세션 격리·비용** — 모든 조회·저장은 세션 저장소 안. 외부 호출은 Calendar 읽기(연결된 경우)뿐이며 유료 API 호출·결제·발송 없음. 모델 호출 0(규칙 엔진) — 리포트 `model_calls:0`.

## 민지 E2E 여정 (`tests/test_award_e2e_minji.py`)

`POST /api/session`(실제 게스트 세션) → `POST /api/passes`(40회 240만 원·8회 사용·6개월 할부 2회 납부·만료일 2027-01-10)
→ P0-02·P0-03 읽기 전용 점검 → `POST /api/internal/tick`(D-5 만료 위험 N09)
→ 운영 종료 공지 `POST /api/notices`(ACTION·남은 이용권 192만 / 남은 할부 160만 분리·요청서 2개)
→ `POST /api/goals` 목표 위임(실제 도구 실행·승인 대기)
→ 요청서 확인 → `POST /api/drafts/{id}/approve` 개별 승인 2건(모의 발송함 2건)
→ `POST /api/award/gmail/links`·`replies`(“30만 원만 먼저 입금” → `partial_accept`, 자동 반영 없음)
→ `PUT /api/cases/{id}/refund-plan`(2027-01-10) → `POST /api/passes/refund-checks` → `POST /api/cases/{id}/refund-check` **partial 300,000원**
→ `POST /api/goals/{id}/advance` **계획 2판 재계획**(누적 300,000·남은 1,620,000)
→ 추가 답변(“남은 162만 원도 1월 20일까지”) → refund-plan 변경 → 계획 3판 → `refund-check` **received(누적 1,920,000·남은 0)**
→ `advance` 목표 **completed** → `GET /api/award/result-report?format=pdf` **돈을 지킨 결과 리포트 PDF**(확인 1,920,000·미회수 0·잠재 예방 금액 아님) + `GET /api/goals/{id}/export?format=pdf`(E04).
