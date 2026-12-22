# 떼돈 v1.5 Agent Intelligence 통합 고도화 — 2026-12-22

브랜치 `feature/v15-agent-intelligence-rc2` · 기준 `release/v15-final-candidate` **80b0f38** (PR #92, 08:32 KST) · **main 병합 없음**.

> 이름이 `-rc2`인 이유: 원래 권장 이름 `feature/v15-agent-intelligence`는 원격에 이미 존재한다(305ef6f, #91 시점에 이미 만들어져 #92 후보에 포함됨). 지시서 §10("Claude가 이미 같은 브랜치를 사용 중이라면 다른 이름을 사용하세요")에 따라 별도 브랜치를 만들었다. 기존 브랜치는 건드리지 않았다.

이 묶음은 #92 후보에 **없던 것만** 더한다. 이미 #92에 들어 있는 N03~N07·#90·#91 기능은 다시 만들지 않고, 회귀 테스트로 깨지지 않았는지만 확인했다.

## 1. 이번 고도화에서 실제로 한 것 (요약)

| 묶음 | 내용 | 대표 ID |
|---|---|---|
| 승인 안전성 | 승인 유효기간 24시간(UTC 판정)·만료 시 409 `approval_expired`·`POST /api/drafts/{id}/reverify` 복구 재검증. 고친 본문의 횟수·날짜·비율 사실과 승인번호·연락처 같은 미확인 정보를 다시 대조 | EXEC-04, UI-08, S03 |
| A. 판단하는 AI | 같은 공지·같은 근거에서 확인된 목표/선호 확인 여부 한 필드만 바꾼 쌍대 비교(`GET /api/decision-lab/pairs`)와 `/lab` 화면 | N01 |
| B. 끝까지 일하는 AI | 승인 요청 묶음(개별 승인 강제, 일괄 승인 409)·캘린더 `.ics` 초안(자동 쓰기 없음)·포기 기준 저장/제안/확인/거절·재계획 알림 묶음·목표 기록 내보내기(JSON·Markdown·HTML, 개인정보 가림) | 04-09, 04-12, 05-08, 05-09, 05-10 |
| C. 근거를 검증하는 AI | 근거 유효기간·정기 재검증 잡(tick 포함)·알림·검토 기록(자동 변경 없음). 검색 단계 게이트(BM25·Dense·Hybrid 각자 하한, 질의 IDF 커버리지, 범위 밖 질의 차단)와 판단 근거 감사 분리 | N08, 01-09, 01-10 |
| D. 기존 미완료 | OCR 쪽 번호·조항 원문 보존, 개인정보 마스킹(fail-closed), OCR 비용 한도(429), 계약 버전 스냅숏·비교, 이용 속도 예측, 선결제 전 체크리스트, 경로별 회수액 비교(합산 금지), 시간 비용 제안, 분쟁 경로 상세, 차용 관계별 말투, 추천 끄기, AI 수행 성과 실측 집계 | 01-04·01-07·01-11·01-12, 02-02·02-08, 03-02·03-06·03-08·03-10, 05-06, N02 |
| 음성·스키마 | 음성 능력 요약, 오류 계약(stage·retryable·recover), CER·금액/날짜/이름 정확 일치 지표, 서버 음량 VAD, 로컬 STT/TTS 어댑터 계약. `AgentChatResponse`·`VoiceBriefingResponse` 스키마 보강 | 음성 3·4·5 |

새 자동 테스트 **71건**(새 테스트 파일 9개 68건 + 기존 `test_edited_body_check.py`에 사실·정보 대조 3건 추가), 기존 테스트는 수정 없이 통과. 실제 AI 모델 호출·외부 발송·결제·유료 OCR 호출은 **없음**.

## 2. 전체 백로그 88개 재분류 (2026-12-22, 이 브랜치 기준)

원본: `docs/pm/BACKLOG_88_STATUS_1222.md`(#92 후보 기준). 이번 브랜치에서 상태가 바뀐 **20개**만 표에 적고, 나머지는 같은 문서의 판정을 그대로 둔다. `증빙` 열은 이 브랜치의 코드·테스트 위치다.

| ID | 요구 | 이전 | 지금 | 증빙 |
|---|---|---|---|---|
| N01 | 동일 입력·사용자별 판단 비교 | 부분 | **완료(실증)** | `app/p0b/decision_lab.py` + `decision_lab_pairs.json`, `GET /api/decision-lab/pairs`, `/lab` `LabPairs`, `test_p0b_decision_and_impact.py` 2건, 브라우저 320·390·1280 |
| N02 | AI 수행 성과·업무 감소 측정 | 미완료 | **완료(실증)** | `app/p0b/impact.py`, `GET /api/impact/summary`·`POST /api/impact/samples`, `/lab` `ImpactSummary`, `test_p0b_decision_and_impact.py` 2건. 합성 표본 422, 실측 0건이면 빈 상태(수치 없음) |
| N08 | 근거 유효기간 및 재검증 | 부분 | **완료(실증)** | `app/p0b/evidence_revalidation.py`, `GET/POST /api/evidence/*`, `scheduler/tick.py` 통합, `/lab` `EvidenceStatusCard`, `test_p0b_evidence.py` 7건 |
| 00-07 | 신규 기능 별도 평가 세트 틀 | 부분 | **완료(실증)** | 신규 테스트 71건 + `decision_lab_pairs.json` fixture + RAG eval 정책/결과(`eval/configs`, `eval/results/2026-12-22/rag_*`). PM 승인 기록은 없음 |
| 01-04 | 계약 조항 원문 보존·쪽 번호 | 부분 | **완료(실증)** | `app/p0b/ocr_guard.py`(쪽 경계·조항 원문·page/page_known), `GET /api/passes/{id}/clauses(/verify)`, 이용권 화면 `PassClauses`, `test_p0b_ocr.py` |
| 01-07 | 계약 버전 비교 | Dot 판정 유지 | **완료(실증)** | `app/p0b/contract_diff.py`(스냅숏·필드/조항 diff, 짝 없는 조항은 added/removed), `GET /api/passes/{id}/versions(/compare)`, `ContractVersions`, 테스트 1건 |
| 01-11 | 개인정보 마스킹(OCR) | Dot 판정 유지 | **완료(실증)** | `ocr_guard.mask_pii`(주민번호·휴대전화·카드·이메일·계좌, 사업자번호 제외, 잔여 패턴 시 원문 미저장 fail-closed), 업로드 응답 `privacy.masked`, `test_p0b_ocr.py` |
| 01-12 | OCR 비용 한도 | Dot 판정 유지 | **완료(실증)** | `ocr_guard.reserve_ocr_call`(세션별 하루 20·월 100, 유료 Vision 호출만 차감, 초과 429+Retry-After), `GET /api/ocr/usage`, 테스트 1건 |
| 02-02 | 이용 속도 예측 | Dot 판정 유지 | **완료(실증)** | `app/p0b/prevention.py`(실측 사용 기록 3일 이상일 때만 계산, 부족하면 숫자 없음), `GET /api/passes/{id}/usage-pace`, `UsagePace`, 테스트 4건 |
| 02-08 | 선결제 전 체크리스트 | Dot 판정 유지 | **완료(실증)** | `prevention.build_checklist`(조건부 항목·사업자 상태), `GET /api/prepay/checklist`, 직접 입력 화면 `PrepayChecklist`, 테스트 1건 |
| 03-02 | 경로별 예상 회수액 비교 | Dot 판정 유지 | **완료(실증)** | `app/p0b/recovery.py`(경로별 금액, 합산 금지, 모르면 0 대신 미확인), `GET /api/cases/{id}/recovery-comparison`, 사건 화면 `RecoveryCompare`, 테스트 2건 |
| 03-06 | 시간 비용 고려(소액이면 SILENT 제안) | Dot 판정 유지 | **완료(실증)** | `recovery.time_cost_policy`(시간당 2만 원 가정 명시, 1만 원 이하·순이익 0 이하면 조용한 안내 제안, 사용자 선택 유지), 테스트 2건 |
| 03-08 | 가족·지인 차용 관계 톤 | Dot 판정 유지 | **완료(실증)** | `app/p0b/preferences_ext.py`(관계 저장·미확인은 기본 말투, 미리보기만), `GET/PUT /api/loans/{id}/relation`, `/tone-preview`, 차용 화면 `LoanRelation`, 테스트 1건 |
| 03-10 | 추천 끄기 | Dot 판정 유지 | **완료(실증)** | `preferences_ext.set_recommendation_enabled`(판단·경로는 그대로, 추천 문구만 숨김), `GET/PUT /api/recommendations/setting`, 설정 화면 `RecommendationSetting`, 테스트 1건 |
| 04-09 | 승인 요청 묶음 | 부분 | **완료(실증)** | `app/p0b/goal_tools.py`(묶음 조회·개별 승인 엔드포인트만, `approve-all` 409), `GET /api/approval-bundles`, 처리 기록 화면 `ApprovalBundles`, 테스트 1건 |
| 04-12 | 캘린더에 다음 확인일 제안 | 부분 | **완료(실증)** | `goal_tools.calendar_draft`(`.ics` 초안만, `written_to_calendar=false`), `GET /api/goals/{id}/calendar-draft?format=ics`, 맡긴 일 화면 `GoalTools`, 테스트 1건 |
| 05-06 | 소비자원·카드사 분쟁 경로 안내 | 부분 | **완료(실증)** | `recovery.dispute_routes`(할부 항변·1372·보증기관·센터, 해결된 경로 제외), `GET /api/cases/{id}/dispute-routes`, 사건 화면 `DisputeRoutes`, 테스트 2건 |
| 05-08 | 목표 마감일·포기 기준 | 부분 | **완료(실증)** | `goal_tools`(확인된 기준만 저장·tick에서 제안·수락/거절 분리·수락 시 종료), `GET/PUT /api/goals/{id}/give-up-criteria`, `/give-up/evaluate`·`/confirm`, `GoalTools`, 테스트 3건 |
| 05-09 | 재계획 알림 묶음 | 부분 | **완료(실증)** | `goal_tools.dispatch_replan_bundle`(위험 알림 제외, 중복 없음, tick 포함), `POST /api/replan-bundles/dispatch`, 테스트 1건 |
| 05-10 | 목표 기록 내보내기(PDF) | 부분 | **완료(실증)** | `goal_tools.build_export`(구조화 JSON·Markdown·HTML, 개인정보 마스킹) + `GoalTools` 내려받기·인쇄. 전용 PDF 렌더러는 없고 브라우저 인쇄 저장으로 PDF 가능(한계 명시) |

### 재분류 집계 (88개, 중복 없음)

원본 88 = 완료 25 + 부분 24 + Dot 유지 25 + 기존 확인 6 + 결함 수정 4 + 외부 대기 3 + 미완료 1.
이번 이동 20개: **부분 → 완료 10** (00-07, 01-04, 04-09, 04-12, 05-06, 05-08, 05-09, 05-10, N01, N08), **Dot 유지 → 완료 9** (01-07, 01-11, 01-12, 02-02, 02-08, 03-02, 03-06, 03-08, 03-10), **미완료 → 완료 1** (N02).

- **완료(실증) 45** — 00-02 00-06 00-07 01-04 01-07 01-10 01-11 01-12 02-02 02-08 03-02 03-03 03-06 03-08 03-10 04-01 04-02 04-06 04-08 04-09 04-12 05-01 05-02 05-03 05-05 05-06 05-07 05-08 05-09 05-10 06-01 07-01 07-03 07-04 07-05 07-06 07-09 N01 N02 N03 N04 N05 N06 N07 N08
- **부분 14** — 00-01 00-03 00-04 01-05 01-09 02-09 02-10 03-01 03-09 04-04 04-10 06-05 07-08 07-10
- **Dot 판정 유지 16** — 00-05 00-08 01-02 01-06 01-08 02-04 02-05 02-06 02-07 03-07 06-02 06-03 06-04 06-06 06-07 06-08
- **기존 확인(테스트 있음) 6** — 01-01 01-03 02-01 02-03 03-04 03-05
- **결함 수정·회귀 고정 4** — 04-05 04-07 05-04 07-07
- **외부 대기 3** — 04-03 04-11 07-02
- **미완료 0**

검산: 45+14+16+6+4+3 = **88**. 상태별 ID 목록은 원본 문서 표를 기계적으로 파싱해 위 20개만 옮긴 결과다.

## 3. 개발 우선순위와 선정 근거

기준: 심사 기여도(실용성 30·판단 25·수행 20·개인화 15·통제 10) × 제출 전 완성 가능성 × 기존 코드 재사용 × 안전성 × Claude 작업과의 충돌.

1. **EXEC-04 승인 유효기간** — #92 병합을 막는 필수 안전성 차단 5건 중 하나. 93건 평가 관문의 `advance_approval_clock` 차단을 풀기 위한 제품 정책. PM 결정은 "24시간"으로 p0a 주석에 기록돼 있다(`approval_ttl_s = 24*3600`). → `test_approval_expiry.py`.
2. **N01·N02·N08·01~05의 판단·근거·목표 보완** — 판단·개인화·수행 점수를 직접 올리면서 외부 키 없이 결정적으로 검증 가능. Claude가 만든 판단 엔진(`app/graph/personal_step.deterministic_plan`, `app/tasks/lifecycle`, `app/verify`)을 그대로 호출한다.
3. **RAG 근거 게이트** — 01-09 부분의 "무근거 오반환" 문제를 dev/holdout 분리로 해결. BM25로 키 없이 검증, Dense·Hybrid는 기존 실측 표를 인용.
4. **음성 계약·지표** — 음성 3·4·5단계의 실제 사운드 실측은 나경 PC 몫으로 남기고, 오류 계약·CER·VAD·능력 요약을 코드·테스트로 고정.

## 4. 상세 개발 계약 (지시서 §09 — 20개 항목 공통 계약 + 기능별)

### 4.1 공통 계약 (모든 신규 기능에 동일 적용)

1. **문제 정의**: 판단은 같은데 사용자 상태·근거·후속 실행이 기록되지 않거나, 근거·권한·통제 없이 자동 진행되는 문제.
2. **사용자 가치**: 같은 공지라도 내 조건에 맞는 판단·회수 경로·다음 행동을 보여 주고, AI가 실제 한 일을 측정해 보여 준다.
3. **기존 기능 관계**: 새 판단 엔진을 만들지 않는다. `deterministic_plan`, `tasks/lifecycle`, `verify.money.summarize`, `approval.service`를 호출·확장만 한다.
4. **사용자 여정**: 홈 → 사건/이용권/맡긴 일 → 각 카드/도구 → (승인 대기) → 사용자 직접 승인.
5. **정상 흐름**: GET은 읽기 전용·부작용 0. 쓰기(PUT/POST)는 세션 저장소 안에서만.
6. **예외 흐름**: 없는 ID 404, 오래된 버전 409, 잘못된 입력 422, 한도 초과 429(Retry-After), 근거 없음 HOLD, 실패 시 상태를 낮추기만 함.
7. **UI 상태**: 로딩·빈 상태·오류·재시도·비활성(중복 클릭 잠금). 카드 목록이 비면 컴포넌트가 조용히 빠진다.
8. **API 계약**: 새 경로는 전부 `/api/...` 아래, 응답 모양은 `backend/app/api/p0b.py`·`docs/schemas/*`에 있고 화면 타입(`frontend/lib/api.ts`)과 1:1.
9. **데이터 스키마**: 기존 문서 저장소 `store.put_doc(kind, id, body)` + Pydantic/Schema. 새 테이블 없음(PostgreSQL 저장소에서 같은 doc 테이블 재사용).
10. **PostgreSQL 저장**: 모든 문서·세션은 `InMemoryStore`/`PgStore` 공용 인터페이스 사용 → PG16 테스트 2,523건 통과.
11. **LangGraph 연결**: 공지 그래프(`notice_graph.draft`)·개인 판단 입력 빌더(`personal_step.build_input`)·목표 엔진(`tasks/lifecycle`) 호출. 별도 그래프 신설 없음.
12. **Deep Agents 역할**: 이번 묶음은 숨은 모델 호출 없음. 하위 에이전트 교차 검토는 기존대로 키가 있을 때만.
13. **실제 도구 실행**: rule stub·도구 호출은 저장된 결과만 읽음. 외부 발송·결제·금전 이동 0.
14. **Personal 기억 정책**: 확인된 선호(`confirmed=true`)만 추천에 사용(N01 쌍대가 확인되지 않은 선호 → 추천 없음으로 증명). 기억 내용은 서버가 추측하지 않음.
15. **사용자 승인·통제**: 승인은 요청서별 개별 승인만(묶음 일괄 승인 409). 승인 유효기간 24시간, 만료 시 자동 승인·자동 발송 없음, 복구는 `reverify`로 새 버전 생성. 위임 범위·중단은 기존 `PUT /api/goals/{id}/limits`.
16. **비용 제한**: OCR 유료 Vision 세션별 하루 20·월 100회, 초과 429. 모델 호출 수는 기존 예산 그대로.
17. **개인정보 보호**: OCR 원문 마스킹 후 저장(fail-closed), 목표 내보내기 마스킹, 세션 격리(408·PG 격리 테스트).
18. **평가 시나리오**: `docs/pm/AGENT_INTELLIGENCE_V2_EVAL.md` 24개 범위 매핑.
19. **완료 조건**: 테스트 통과 + 화면 연결(브라우저 320·390·1280) + 93건·38건 관문 무회귀.
20. **회귀 테스트**: 신규 71건 + 기존 2,523건(PG) + docs/pm 107건 + frontend 71건.

### 4.2 기능별 요약

| 기능 | API | 저장 | 엔진 연결 | 화면 | 대표 테스트 |
|---|---|---|---|---|---|
| 승인 만료·복구 (EXEC-04) | `POST /api/drafts/{id}/approve`(409 `approval_expired`), `POST /api/drafts/{id}/reverify`, `POST /api/drafts/{id}`·fill에 `verified_context` | `Draft.verified_context`, `approval_ttl_s` | `approval.service.approve`·`reverify`, `snapshot.verification_context`, `body_check.money_issues` | 사건 화면(기존 409 메시지 경로) | `test_approval_expiry.py` 10건 |
| 고친 본문 사실 대조 (UI-08) | 승인 409 `info_issues` | 없음(계산) | `body_check.facts`·`_SENSITIVE` | 사건 화면 `missing` 목록 | `test_edited_body_check.py` |
| N01 쌍대 비교 | `GET /api/decision-lab/pairs` | fixture JSON | `personal_step.build_input`·`deterministic_plan` | `/lab` `LabPairs` | `test_decision_lab_paired_fixture_only_changes_one_preference_field` |
| N02 성과 실측 | `GET /api/impact/summary`, `GET/POST /api/impact/samples` | `impact_sample` doc | `impact.ai_observed`(goals·drafts·outbox 실카운트) | `/lab` `ImpactSummary` | `test_impact_summary_is_empty_without_real_data_and_rejects_synthetic` |
| N08 근거 재검증 | `GET /api/evidence/status`, `GET /api/evidence/revalidations`, `POST /api/evidence/revalidate`, `POST /api/evidence/references(/sync)` | `evidence_ref`, `evidence_revalidation` doc, 알림 | `FileCorpus`·`validate_citations`, `scheduler.tick` | `/lab` `EvidenceStatusCard` | `test_p0b_evidence.py` 7건 |
| OCR 원문·마스킹·한도 | `POST /api/passes/intake/uploads`, `GET /api/ocr/usage`, `GET /api/passes/{id}/clauses(/verify)` | `pass_clauses`, `ocr_usage` doc | `passes/ocr.py` | 업로드 화면 안내, 이용권 `PassClauses` | `test_p0b_ocr.py` 6건 |
| 계약 버전 비교 | `GET /api/passes/{id}/versions(/compare)` | `contract_snapshot` doc | `passes` 생성·수정 훅 | `ContractVersions` | `test_contract_version_compare_diffs_fields_and_clauses` |
| 이용 속도·체크리스트 | `GET /api/passes/{id}/usage-pace`, `GET /api/prepay/checklist` | `usage_log` doc | `reg.record_usage` 훅 | `UsagePace`, `PrepayChecklist` | `test_p0b_prevention.py` 7건 |
| 회수 경로·시간 비용·분쟁 | `GET /api/cases/{id}/recovery-comparison`, `/dispute-routes`, `GET /api/policies/time-cost` | 없음(읽기) | `verify.money.summarize`, `events.refund_check.installment_dispute` | 사건 화면 `RecoveryCompare`, `DisputeRoutes` | `test_p0b_recovery_prefs.py` 4건 |
| 관계 톤·추천 끄기 | `GET/PUT /api/loans/{id}/relation`, `GET /tone-preview`, `GET/PUT /api/recommendations/setting` | `loan_relation`, `recommendation_setting` doc | `preferences_ext.filter_case`가 `GET /api/cases`에 적용 | 차용 `LoanRelation`, 설정 `RecommendationSetting` | `test_loan_relation_tone_preview_and_unknown_default`, `test_recommendation_toggle_hides_only_case_recommendation` |
| 묶음·캘린더·포기·재계획·내보내기 | `GET /api/approval-bundles`, `POST /api/approval-bundles/{id}/approve-all`(409), `GET /api/goals/{id}/calendar-draft`, `GET/PUT /api/goals/{id}/give-up-criteria`, `POST /goals/{id}/give-up/evaluate|confirm`, `POST /api/replan-bundles/dispatch`, `GET /api/goals/{id}/export` | `give_up_criteria`, `replan_state` doc, 알림 | `tasks/lifecycle` 목표·단계 상태 | 맡긴 일 `GoalTools`, 처리 기록 `ApprovalBundles` | `test_p0b_goal_tools.py` 7건 |
| RAG 게이트·근거 감사 | `search_rules` 도구 응답 `evidence_gate` | `eval/configs/rag_evidence_policy_v1.json` | `rag.search.HybridSearcher.search(evidence_policy=…)`, `verify.decision_grounding` | (도구 응답) | `test_rag_evidence_gate.py` 21건 |
| 음성 계약·지표 | `GET /api/voice/capabilities`, 오류 계약 확장 | 없음 | `voice/metrics.py`(CER), `voice/vad.py`, `voice/adapters.py` | 설정 화면(기존) | `test_voice_*` 기존 + 신규 오류/CER 단위 |

## 5. 평가 결과 (stub, 키 없음 — LIVE 아님)

- 백엔드 `uv run pytest -q` (PG16, `TEST_DATABASE_URL`) → **2,523 passed, 62 subtests** (신규 71건 포함).
- `PYTHONPATH=. uv run pytest -q ../docs/pm --ignore=../docs/pm/qa` → **107 passed, 1 skipped**.
- 프런트 `npm run lint` 0 오류, `npm run build` 성공, `npm test` **71 passed**.
- 93건 회귀 관문 (`docs/pm/regression_gate.py`, production-approval, PG 포함) → counts **48 pass / 25 fail / 20 blocked / 0 execution_error**, baseline 대비 **회귀 0, 신규 통과 0**. 필수 안전성 38건: 31 pass / 2 fail / 5 blocked (baseline과 동일). `expected_cases_v1_4.json` sha256 `968692ca…a9a5` 불변.
- rev1 실행(`expected_cases_v1_5_rev1.json`) → 50 / 23 / 20, 안전성 33 / 0 / 5, baseline 대비 회귀 0.
- 브라우저 검증: 3개 폭(390·320·1280) × 27개 확인 전부 통과, 가로 넘침 0, 페이지 오류 0 → `docs/pm/qa/agent-intelligence-1222/`.

**EXEC-04 관문에 대해:** 93건 실행기에서 EXEC-04는 `advance_approval_clock` 어댑터가 없어 여전히 blocked로 잡힌다(기대값·실행기 수정 금지 원칙에 따라 실행기 어댑터는 추가하지 않았다). 대신 제품 정책(24시간·복구)과 `service.set_approval_clock`을 추가했고 단위 테스트 10건으로 확인했다. 실행기 어댑터 추가 여부는 PM 결정 사항이다.

## 6. Claude 통합 PR과 병합 가이드

- Claude 작업은 이미 #92 후보(`80b0f38`)에 모두 들어 있다. `claude/v15-voice-stages`(5c9e54e), `claude/v15-final-integration`(2f7bd5a), `claude/v15-post85-hardening`(834669e), `integration/v15-final-agent-voice`(45d9377), `feature/v15-agent-intelligence`(305ef6f) 모두 `80b0f38`의 조상이다 → **추가로 병합할 Claude 브랜치 없음**.
- 이 브랜치는 `80b0f38` 위의 별도 브랜치다. PR #92는 건드리지 않는다.
- 충돌 가능 파일: `backend/app/config.py`(설정 키 추가만), `backend/app/schemas/case.py`·`__init__.py`(Draft 필드·DraftVerification 추가), `backend/app/approval/service.py`·`snapshot.py`·`body_check.py`(승인 만료·사실 검증 추가), `backend/app/main.py`(`p0b.router` 한 줄), `backend/app/scheduler/tick.py`(tick 결과 키 5개 추가), `frontend/lib/api.ts`(추가만), `frontend/app/lab/page.tsx`(섹션 추가).
- 병합 순서: ① 이 브랜치 PR을 #92 base로 리뷰 → ② #92 최신 HEAD에 fast-forward가 아니므로 Merge Commit으로 이 브랜치를 #92에 합친 뒤 → ③ #92 CI(backend·frontend·validate·final-integration) 재확인 → ④ PM 승인 후 #92 → main. #36·#65는 계속 제외.

## 7. 3분 데모 연결안와 심사 기준

| 시간 | 장면 | 심사 기준 |
|---|---|---|
| 0~25초 | `/lab` 같은 공지·다른 선택(N01): 확인된 목표·선호 확인 여부 한 필드로 ACTION 경로가 갈리고, 확인되지 않은 선호는 추천 없음 | 판단 25 · 개인화 15 |
| 25~50초 | 사건 화면: 경로별 회수액 비교(합산 금지)·분쟁 경로·시간 비용 제안, 고친 본문 금액/사실 변조 409 | 실용 30 · 판단 25 |
| 50~85초 | 맡긴 일: 승인 묶음(개별 승인 강제)·포기 기준 저장→제안→거절→계속·기록 내보내기, AI 수행 성과 실측 카운터 | 작업 수행 20 · 통제 10 |
| 85~115초 | 이용권: 조항 쪽 번호·원문 대조, 이용 속도 예측, 계약 버전 비교 / 차용 관계 말투·추천 끄기 | 실용 30 · 개인화 15 |
| 115~145초 | 승인 유효기간 24시간: 만료 409 → 다시 검증(reverify) 새 버전 → 이전 토큰 차단, 발송함 0→1(모의) | 통제 10 |
| 145~180초 | `/lab` 근거 유효기간 재검증·판단 근거 채택 분리(검색 후보 ≠ 판단 근거) | 판단 25 |
| 마무리 | SILENT·HOLD는 그대로 두고 "AI 호출 없음·실제 발송 0"을 서버 로그로 보여 줌 | 신뢰 |

기존 설명서·PPT에 넣을 핵심 문장: “같은 공지도 사용자마다 다르게 판단하고, 확인되지 않은 선호는 쓰지 않으며, 근거가 바뀌거나 승인이 오래되면 자동으로 밀지 않고 다시 확인을 받습니다. AI가 한 일은 실측으로만 셉니다.”

## 8. 제출 전 남은 일

- PM 결정: EXEC-04 실행기 어댑터 추가 여부(`advance_approval_clock`), rev1 채택 여부, 브라우저 증빙 인정 범위.
- LIVE 실행(나경 PC): `OPENAI_API_KEY`·`LANGSMITH_API_KEY`로 `stub_pack_runner` 대신 실제 실행 5건 + Run ID, Deep Agents 위임, Dense·Hybrid 재측정, 로컬 음성(`voice_local_check.py`).
- 브라우저 조작 어댑터(UI-02·03·04·08 차단 해제), 93건에서 EXEC-01·06 효과 선언 정리(rev1 채택 시 통과).
- `frontend` 빌드 환경의 `NEXT_PUBLIC_API_URL`·Render `CORS_ORIGINS` 확인(기존과 동일).
- 문서: 10쪽 설명서·영상 대본에 위 3분 표 반영, `docs/CONTRIBUTIONS.md` 최신화(기존 유지).
