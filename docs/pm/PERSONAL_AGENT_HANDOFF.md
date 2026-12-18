# Personal AI implementation — independent component
- `backend/app/agents/personal_classifier.py`: LangChain structured candidate classifier (literal evidence excerpt required). Never accepts the model's output as verified facts.
- `personal_identity.py`: semantic key for verified structured facts, scoped by owner, agreement, event kind and terms version. Host supplies normalized facts; raw language extraction and history lookup are separate.
- `personal_graph.py`: LangGraph precheck → conditional decision or end; contains no writes. Host supplies authorization, corrected facts, resolved routes, dedup and cycle history.
- `personal_policy.py`: deterministic decision plan (not persistence), KST deadline, confirmed preferences, refusal/response/sent scope, checklist, recommendation and stale approval invalidation request.
- `skills/silence-policy/SKILL.md`: skill source, root path subject to tech lead's convention. `personal_skill.py`: read-only LangChain tool for Deep Agents host, bound to authorized facts. The builder mounts the skill root with write access denied and passes the authorized tool; the host still must integrate the agent. No external send tool.
- 30 policy-layer fixture inputs and expected plans in `backend/tests/fixtures/personal/`; not 93 full service fixtures. No claim of actual UI/DB/outbox/LLM trace verification.
- Integration: validate EventEnvelope and session, load verified agreement facts + confirmed preferences + scoped ledger; call graph, map local reason to shared enum (unmapped reasons must not be coerced), apply only authorized plan atomically after rechecking snapshot. No direct edits to other members' APIs or schema.
- Test locally: `cd backend && PYTHONPATH=. python -m unittest discover -s tests -p 'test_personal_policy.py'` and `... -p 'test_personal_fixtures.py'`. Actual graph and Deep Agents tool invocation tests pass with local dependencies and a deterministic test model (not a live LLM).
- Remaining team integration: shared schemas/adapter, live model runtime and main-graph host integration, actual versioned store, LangSmith and single-call comparison, runtime budget enforcement. No fake Run IDs.

## Independent evaluation
`cd backend && PYTHONPATH=. python scripts/evaluate_personal.py` runs all 30 synthetic inputs through the actual LangGraph and checks 4 paired groups. `--baseline-model provider:model` invokes an explicitly configured Single-call model and includes observed usage; `--trace` opts into LangSmith. Real live-model accuracy, usage and hosted Run IDs have not been measured. The policy test report cannot substitute for service acceptance.

## 12/16 추가 연결
- personal_contract.py: #19 deadline source_ref/hash/id, owner/ref, terms_version, 발생 시점 검증 후 pure policy 연결. #19 실제 producer와 6/6 로컬 통과. 단순 당일 점검은 알림 선호를 따르고, 서버가 별도 입금 확인 필요 사실을 넘긴 때만 HOLD(신규 reason 계약 필요). 늦은 D-3은 소급 알림 금지. 저장소/호출 위치는 영우 담당.
- personal_notice.py: 후보 분류와 서버 검증 사실을 분리. S09 영향 확인 여부에 따라 ACTION/SILENT/HOLD. #17 stub의 S09-B/C 실패를 실제 서비스에서 대체하는 연결 지점이며, 현재 독립 모듈임.
- classifier 12개 synthetic label fixture 및 실제 모델 CLI: `cd backend && PYTHONPATH=. python scripts/evaluate_personal_classifier.py --model openai:<configured-model> [--trace]`. 키는 환경변수로만 설정. 실제 모델 결과 및 hosted run ID는 미확보.
- Single-call 비교 CLI가 baseline 실패도 exit status에 반영; trace opt-in은 키 필요. 30/30 그래프, paired 4/4, 개인 정책 관련 25 tests 통과. #19 producer 결합 6/6은 별도.

## Verified event graph entry points
- Notice: `build_notice_graph(model).invoke({"text": selected_notice, "verified": server_context, "goal": confirmed_goal, "goal_confirmed": confirmed})`. Auth, duplicate, source and remaining-use checks run before classification; classification cannot modify verified facts. Model errors propagate as execution errors. S09 impact true/false/unknown is respectively ACTION/SILENT/HOLD after classification. Blank or fabricated excerpts become uncertain.
- Deadline: `evaluate_deadline_graph(event, loan, profile, authorized_owner_id=..., declined_cycles=..., responded_cycles=..., sent_cycles=...)` validates the #19 envelope and uses the same LangGraph policy. A D-3 event cannot produce a D0 reminder after a preference change; inactive loans remain silent. The host must provide authorized current records and scoped history, and own persistence and approval.
- Local regression: 31 Personal tests, 30 synthetic policy cases, 4 paired groups, and 6 #19 producer checks. Model graph tests use a structured-output test double. The API host, persistent storage and live model are not claimed as integrated.

## Read-only event history and S13 guard
- `personal_history.evaluate_history_graph`: compute exact/semantic duplicate, event ordering and route scope from previously committed verified records; live/replay, owner, agreement, kind and terms version are isolated. S08 preserves only unresolved routes and filters new facts to affected paths. No persistence or duplicate-ID reservation; host must supply authenticated history and commit atomically.
- `personal_completion.completion_plan`: S13 completion eligibility from current verified principal/interest repayment allocations, unique evidence and same target version/hash confirmations; pending/reversed evidence, partial balance, stale hash/version, one-sided or withdrawn consent fail closed. Returns a read-only plan and invalidation flag, not a stamp or store write. The host owns snapshot hashing and atomic state transition. Checked against actual #16 schema on #19 checkout: 6/6.
- Classifier evaluation can capture actual provider usage via include_raw; unavailable token counts stay null. LangSmith upload is opt-in. No real model key was available here.
- Local tests: 41 Personal tests, 51 subtests; 44/44 policy graph cases, paired 4/4; #19 deadline producer 6/6 and completion guard 6/6. Independent test data and model doubles are not service or LIVE results.

- Notice history entry point combines authenticated duplicate/order and unresolved-route precheck with the actual notice classifier graph. `resolve_shared_reason` validates existing enum values; only an explicitly approved alias supplied by the host may translate a new reason. No shared enum change; proposed codes require team agreement.

## Current integration surface (supersedes earlier counts)
- Local: 62 tests + 51 subtests; 44/44 independent policies, 4/4 paired groups. Deep Agents test reads the actual skill file and calls the policy tool with a deterministic local model.
- `evaluate_notice_history_graph`: history gate, candidate classifier, optional budget and retrieval/citation selector. Legal evidence-required ACTION needs three distinct literal sources; missing grounding becomes HOLD. Only category is sent to search. Host must provide trusted search and a deterministic citation selector.
- `evaluate_repayment_graph`: authenticated event/snapshot scope, committed history gate and S13 completion guard. `approval_current` compares owner/agreement/terms/preference/repayment version and artifact hash. Host must perform atomic recheck and commit.
- Budget: per-run reservations and one-time settlement; bounded classifier and optional Deep Agents middleware reserve before dispatch and require provider usage. Provider must support max_tokens and reliable token counting. Remote cancellation and hard input-token accounting still require host/provider enforcement.
- `PYTHONPATH=. python scripts/personal_langsmith_dataset.py`: dry-run 44 synthetic cases; `--upload` explicit hosted creation. No upload or live run was performed without configured credentials.
- Actual API, DB, UI, hosted traces and live baseline remain integration evidence, not local test results.

## 기획안 v1.4 정합 (12/16, supersedes counts above)
- 말투 추천 정책(v1.4 09-2): `tone_choice` 우선순위 = 약속별 말투 > 확인된 기본 말투 > 담백하게. ACTION 기한 계획에 `tone_reason` 한 줄을 함께 반환해 H7 · H7s에서 "왜 이 말투인지"를 보여 준다. 기분 · 성격 추정 문구는 만들지 않고, 금액 · 날짜 · 선택지 3종은 말투와 무관하게 그대로다. SILENT/HOLD에는 `tone_reason`이 없다.
- 개인화 대표 ①(v1.4 09 · 12-A): 같은 운영 종료 공지에서 이용 이력만 다른 `S05-A-policy`(ACTION) ↔ `S05-D-policy`(SILENT) paired 그룹 추가. 경로별 차이(B 카드 경로 제외 · C 보증 확인)는 서비스 money/routes 결과로 검증한다(#18 manifest `history-pass`).
- Local: 101 tests + 56 subtests, 45/45 independent policies, 5/5 paired groups. #14 · #17 · #16 · #19 · #15 · #18 · #20 · #21 순서 로컬 병합 시뮬레이션에서 충돌 0, backend 테스트 전부 통과(이번 변경 포함 284 passed), #19 producer 6/6 · completion guard 6/6. LIVE 모델 · LangSmith Run ID는 키가 없어 여전히 미측정이다.

## 실패 분기 · 재시도 · 인용 시점 · LIVE 실행 (12/17, supersedes counts above)
- **호스트 진입점 계약 변경**: `evaluate_notice_history_graph`는 이제 실행 실패를 예외 대신 `{"plan": HOLD execution_failed, "failure": "<예외 클래스명>"}`로 돌려준다. 모델 타임아웃 · 예산 초과 · 제공자 오류가 여기에 해당하며, 절대 ACTION이 되지 않는다. 권한 · 범위 오류(PermissionError, TypeError)는 그대로 예외다. 오류 메시지 · 사용자 원문은 결과에 담지 않는다. 직접 그래프를 쓸 때는 `run_notice_graph(graph, state)`로 같은 계약을 얻는다. `execution_failed`는 공용 enum 결정 대상이다(#18 `reason_mapping_proposal.json` `decision_request_1217`).
- **구조화 출력 재시도**: 분류는 `classify_with_retry`(기본 2회)를 쓴다. 형식이 깨진 출력만 1회 재시도하고, 두 번 다 깨지면 `uncertain` → HOLD다. 입력 오류 · 예산 초과 · 권한 오류는 재시도하지 않는다. 형식이 깨진 응답의 토큰도 예산에 정산된다.
- **검색 실패**: 검색 도구 예외는 HOLD(`evidence_conflict`, "검색에 실패했어요")다. 검색 예산 초과는 실행 실패 HOLD로 처리된다.
- **인용 시점 검증(선택)**: `Evidence`에 `document_id` · `version` · `effective_from`이 추가됐다. 호스트가 `as_of`(KST 날짜 ISO)를 넘기면 다음 경우 모두 HOLD가 된다. 기존 계약(정확한 인용 · 서로 다른 출처 3개)은 그대로다.
  - 시행일이 없거나 미래인 근거
  - 같은 문서인데 버전이 다른 근거(상충)
- **LIVE 한 줄 실행**: `PYTHONPATH=. python scripts/run_personal_live_eval.py --model <provider:model> [--trace] [--upload-dataset] --out ../docs/pm/runs/personal_live.json`
  - 내용: 분류 38건(오탈자 · 복합 · 모호 · 인젝션 · 구어체 태그별), 정책 45건 + Single-call 비교, 선택적으로 LangSmith 데이터셋 업로드
  - 보고서 기록 항목: 커밋 · 작업 트리 변경 여부 · 픽스처 해시 · trace id · 정확도 · P50/P95 · 토큰
  - 실패한 단계는 `error_type`만 남기고 수치는 비워 둔다.
- Local: 141 backend tests + 56 subtests(브랜치 단독), 신규 점검 40개(`tests/test_personal_checklist.py`), 무작위 2,000개 조합 불변식, 45/45 정책, 5/5 paired. LIVE · Run ID는 여전히 미측정이다.

## 리뷰 반영 (12/17 오전, supersedes the 12/17 section above where they differ)
- **호스트 진입점**: 이제 `PermissionError`만 예외로 전파되고, 나머지(`TypeError` 포함)는 모두 HOLD `execution_failed` + `failure`로 돌아온다.
- **인용 검증 필수 조건**: `as_of`가 필수다. 없으면 근거 검증 없이 HOLD("판단 기준 날짜를 확인해 주세요")다. 인용되는 출처는 아래를 모두 갖춰야 한다. 최소 근거 수는 출처 ID가 아니라 **서로 다른 문서 수**로 센다. 같은 인용문이 두 번 나오거나, 같은 문서의 버전이 다르면 실패다.
  - `document_id` · `version` · `effective_from`
  - 시행 기간 안(`effective_until` 미포함, `repealed` 아님)
  - 여름님 검색 도구 출력은 이 `Evidence` 필드에 맞춰 주면 된다.
- **검색 · 인용 선택 토큰 계측**: 모델을 쓰는 도구는 `token_ceiling`을 선언하고 `last_tokens`를 보고한다. 보고가 없으면 실패한다. 순수 조회는 `metered: False`로 기록한다. 결과는 `retrieval_usage`로 돌아온다.
- **Deep Agents 하위 에이전트**: 기본 general-purpose 하위 에이전트가 실행 예산 밖에서 돌던 문제를 고쳤다. 이제 같은 예산 미들웨어를 명시적으로 받는다(수정 전 3회 · 30토큰 → 수정 후 4회 · 45토큰). 위임 결과는 설명용이다. 예산 소진이나 사용량 미보고는 실행을 멈춘다.
- **Single-call 공정 비교**:
  - 출력 범위: Plan 전체 필드
  - 정책 문서: SKILL.md 원문
  - 이유 코드 목록과 판정 함수(`plan_matches`): 그래프와 같은 것을 씀
  - 실행마다 trace id를 기록함
- **전체 파이프라인 LIVE**: `evaluate_personal_pipeline.py`는 실제 모델로 공지 12건을 처리한다(분류기 → 정책). 같은 원문 · 같은 검증 맥락에서 Single-call과 비교하고 정확도 · 불필요 알림 · 필수 알림 누락을 센다.
- **LIVE 실행기 게이트**: 아래 중 하나라도 미달이거나 단계 오류가 나면 종료 코드 1이다.
  - 분류 정확도 ≥ 0.95
  - 인젝션 신뢰 0건
  - 파이프라인 정확도 ≥ 0.95
  - 불필요 알림 · 필수 알림 누락 0
  - 정책 1.0
  - 실행 오류율 ≤ 0.05
- **보고서 출처 기록**: 픽스처 SHA-256 전체를 남긴다. git 확인이 실패하면 `dirty: null`, `provenance_error: true`로 표시해 '깨끗함'과 구분한다.
- **미해결**: 인용이 판단을 의미상 뒷받침하는지(P1-05)는 여름님 코퍼스와 LIVE 평가가 있어야 측정할 수 있다.

## 최종 고도화 (12/17 오전, 앞 절의 수치를 대체)

**새 모듈**
- `personal_grounding.py`: 근거가 판단을 실제로 뒷받침하는지 검사한다.
  - 판단 사유별 필수 근거 유형(`REQUIRED_SUPPORT`), 적용 대상, 인용문 안의 근거 단어 · 부정 표현, 상충 근거, 문서 내 인젝션
  - 실패 사유를 구조화해 `grounding.failures`로 돌려준다
  - 검색 결과 어댑터 `from_search_results`
  - 선택형 판정 모델(judge)은 거절만 할 수 있고, 통과시킬 수는 없다
- `personal_entry.py`: 호스트 연결 계약.
  - `PersonalNoticeInput`(정의되지 않은 필드 금지), `PersonalResult`, `allows_draft`, `decide_notice`
  - `personal_node`는 `personal_input` 키를 읽고 `personal` 키만 쓴다
- `personal_skill.run_skill_agent`: 판단은 항상 결정형 정책이 한다.
  - 실패하거나, 응답이 비었거나 잘못되면 HOLD `execution_failed`
  - 연결 오류만 1회 재시도한다
  - 설명이 판단과 다르면 설명을 버린다
  - 위임은 1회까지, 하위 에이전트는 재위임 금지

**바뀐 계약**
- 근거가 필요한 공지는 `agreement_type`과 `as_of`가 필수다.
- 인용은 `(source_id, 원문 인용, 근거 유형)` 세 값이어야 한다.
- 토큰 상한은 로컬 UTF-8 바이트로 계산한다. 제공자 토큰 카운터는 네트워크와 유료 호출을 쓰기 때문에 더 이상 쓰지 않는다.
- 기한이 지난 이벤트는 SILENT `deadline_passed`다.

**평가**
- 콜백 기반 사용량 계측(`UsageMeter`): 보고되지 않은 사용량은 null로 남긴다.
- 개발용 / 별도 평가용(holdout) 데이터를 분리했다. 분류 38 + 16건, 파이프라인 12 + 8건.
- 케이스 누락 · 중복 · 빈 실행은 실패로 처리한다.
- 품질 게이트: 개인화 비교 묶음 100%, 에이전트와 Single-call 각각의 오류율, 공식 실행의 출처 확인 · LangSmith Run ID 조회.
- `--repeat`(편차), `--compare`(개선 전후), `--dry-run`(키 없이 준비 확인), `personal_report.py`(제출용 Markdown).
- 실행 명령과 비용 계산은 #18 `PM_FINAL_PACKAGE.md` 8장에 있다.

**검증**
- 브랜치 단독: backend 215개 이상 통과 + 57 subtests
- 최신 팀 PR 로컬 병합: 409 passed, ruff · 포맷 · 프론트 빌드 통과
- 독립 정책 46/46, 개인화 비교 묶음 5/5
- 정책 21개 항목 매트릭스: `PERSONAL_POLICY_MATRIX.md`
- LIVE와 실제 법령 기반 정확성은 미측정이다(키 · 코퍼스 없음).

## 리뷰 반영 (12/17 10시, 앞 절과 다르면 이 절이 우선)
- **근거 필요 여부는 서버가 정한다.** `search_required`와 `grounding_required`가 판단 사유를 보고 결정한다. `closure_with_remaining` · `suspension_affects_agreement` · `succession_notice`인 ACTION은 `unresolved_legal_question=False`여도 근거가 필요하다. 호출자 플래그는 요구를 추가만 할 수 있고, 뺄 수는 없다.
  - 근거 도구가 없거나 검증에 실패하면 HOLD다.
  - `allows_draft`는 이 사유들에 대해 `grounding.ok is True`를 요구한다(`None`이면 안 됨).
- **규칙 기반 선택기 `rules_selector`**(모델 없음): 필수 근거 유형마다 시행 중이고 적용 가능한 근거 문장을 하나씩 고른다. 근거 유형은 근거 후보가 적은 것부터 처리해서, 서로 다른 문서를 쓸 수 있게 한다.
- **합성 코퍼스**: `tests/fixtures/personal/synthetic_corpus.json`은 합성 데이터이고 실제 법령이 아니다. LIVE 파이프라인 평가의 에이전트 쪽은 이 코퍼스로 근거를 확인한다. Single-call도 같은 근거 문단을 받는다. 보고서에는 `corpus: synthetic`, `assurance: rules_only`가 찍힌다.
- **공식 실행**: `--official`은 `--trace --verify-runs` 없이 실행할 수 없다. 평가한 모든 행에 Run ID가 있어야 하고, 전부 조회돼야 한다(`rows_without_run_id == 0`). 출처 확인에서 `docs/pm/runs` 결과물은 제외한다.
- **한계**: 근거 검증은 단어 · 메타데이터 규칙이다. 실제 코퍼스 연결과 주석 검토 전에는 의미 검증이나 법적 정확성을 완료로 보지 않는다.
- **로컬 결과**: 브랜치 단독 221 passed. 최신 팀 PR 병합 415 passed. 정책 46/46, 개인화 비교 묶음 5/5.


### Notice routing update

The pure policy graph now returns HOLD/citation_not_verified for impacted notices.
Only the notice graph may produce a grounded notice ACTION. Correction remains a
state invalidation, not a draft. The five affected policy fixtures now test the
routing guard; they are not end-to-end notice acceptance evidence. S05 goal
personalization and S09 impact branches remain candidate-level tests, and closure
has a separate candidate test. Historical five-group policy paired scores are not
comparable to the revised four-group policy suite. Host routing and actual corpus
validation remain integration requirements.
