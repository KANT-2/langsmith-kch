# PM 최종 패키지 (12/17 기준)

나경 담당 범위(#18 · #20)의 결정, 연동 계약, 통합 결과, 성능, 실패 사례, LIVE 실행 절차를 한곳에 모았다. 수치는 모두 실제로 실행해서 나온 값이다. 실행하지 않은 값은 **미측정**으로 적는다.

**상태 구분**

| 상태 | 뜻 |
|---|---|
| 구현 완료 | 코드가 있음 |
| 독립 검증 완료 | 결정형 · 합성 데이터 테스트를 통과함 |
| LIVE 검증 완료 | 실제 모델 + LangSmith Run ID가 있음 |
| 서비스 통합 완료 | 실제 API · DB · UI에서 확인함 |
| 외부 의존성 차단 | 키나 팀원 작업이 있어야 진행할 수 있음 |

## 1. 최종 Personal 정책 결정표

| 결정 | 내용 | 근거 |
|---|---|---|
| 판단 주체 | 모델은 공지 분류 후보만 낸다. ACTION · SILENT · HOLD는 검증된 사실로 결정형 정책이 정한다 | `personal_policy.py`, `personal_classifier.py` |
| 실패 처리 | 모델 타임아웃 · 예산 초과 · 형식 오류 · 제공자 오류는 모두 HOLD `execution_failed`이고, 요청서 초안을 만들 수 없다. 권한 오류만 예외로 올린다 | `run_notice_graph`, `run_skill_agent`, `allows_draft` |
| 근거 | 근거가 필요한지는 서버가 판단 사유로 정한다(`closure_with_remaining` · `suspension_affects_agreement` · `succession_notice`). 호출자 플래그로는 끌 수 없다. 이 ACTION은 다음을 모두 만족해야 하고, 하나라도 빠지면 HOLD다. `allows_draft`도 검증된 근거를 요구한다 | `personal_grounding.py`, `grounding_required` |
| | · 판단 사유별 필수 근거 유형을 모두 갖춤 | |
| | · 계약 유형에 적용되는 근거임 | |
| | · 인용문 자체에 근거 단어가 있고 부정 표현이 없음 | |
| | · 시행 중이고 버전이 하나로 맞음 | |
| | · 서로 다른 문서 2개 이상 | |
| | 상충 근거, 인젝션이 의심되는 문서, 검색 실패도 HOLD다 | |
| 기한 | D-3 · D0 알림은 사용자가 고른 시점에만 보낸다. 기한이 지난 뒤에는 늦은 알림을 보내지 않는다(SILENT `deadline_passed`). 잔액이 남은 D0은 HOLD `payment_check_required`다 | `test_overdue_is_silent_never_a_late_reminder` |
| 말투 | 우선순위는 약속별 말투 > 확인된 기본 말투 > 담백하게다. 이유를 한 줄로 보여 주고, 금액 · 날짜 · 판단은 말투에 따라 바뀌지 않는다 | `tone_choice` |
| 선호 | 확인되지 않았거나 충돌하는 선호는 무시한다. 선호가 바뀌면 이전 승인은 무효다 | `test_preference_lifecycle`, `approval_current` |
| 하위 에이전트 | 위임은 1회까지, 하위 에이전트는 다시 위임할 수 없다. 같은 실행 예산을 쓰고 쓰기는 금지다. 설명이 판단과 다르면 설명을 버린다 | `test_personal_deep_agents.py` |
| 발송 | Personal 모듈에는 전송 코드가 없다(정적 검사). 발송함은 호스트 몫이다 | `test_personal_modules_have_no_transport` |

S01~S15의 항목 21개 매핑은 #20 `docs/pm/PERSONAL_POLICY_MATRIX.md`에 있다. 각 행이 가리키는 테스트가 실제로 있는지 테스트로 검사한다.

## 2. 기획안 v1.4 ↔ 구현 불일치 (현재 남은 것)

| 항목 | 기획안 | 현재 구현 | 처리 |
|---|---|---|---|
| 공지 API 판단 | Personal + Deep Agents 그래프 | #17 공지 API는 아직 임시 파이프라인(stub) | 영우님: `personal_node` 연결 (4장) |
| 기한 경과 사유 | 명시 없음 | `deadline_passed` 신설 | 공용 이유 코드 결정 요청에 추가함 |
| 근거 인용 수 | '근거 조항 인용' | 서로 다른 문서 2개 이상 + 근거 유형 충족 | 기획안 10-1 문구를 구현 기준으로 맞추면 됨 |
| 서비스 93건 | 전부 실행 | 19 통과 · 3 실패 · 71 차단 (5장) | 통합 후 다시 실행 |

v1.4 ↔ 정책 v1.5 정합 결과와 의사결정 기록은 `TRACEABILITY.md`에 있다.

## 3. 공용 ReasonCode 결정 요청

`reason_mapping_proposal.json`의 `decision_request_1217`에 정리했다. 새 코드는 12개로, 기존 11개에 `deadline_passed`를 추가했다. 영우님이 코드별로 공용 목록에 추가할지, 기존 값으로 대신할지 고르면 된다. 정해지기 전에는 Personal이 목록에 없는 값을 공용 필드에 쓰지 않는다(`resolve_shared_reason`이 차단).

## 4. 팀원별 연동 계약

### 영우님 (테크 리드)
- **입력**: 호스트 그래프 상태의 `personal_input` 키에 `PersonalNoticeInput`을 넣는다. 정의되지 않은 필드는 거부된다. 값은 호스트가 검증한 사실만 넣는다.
- **출력**: `personal` 키 하나에만 쓰고, 다음 이벤트가 오면 결과 전체를 새로 바꾼다. 호스트의 다른 키는 건드리지 않는다. 독립 통합 테스트로 확인했다.
- **요청서 초안 조건**: `allows_draft(result)`가 True일 때만 만든다.
- **D0 이벤트**: `payment_check_required = (잔액 > 0) and (확인된 상환 없음)`을 서버가 계산해서 넘긴다.
- **승인 직전**: `approval_current`로 약속 조건 · 선호 · 상환 버전과 요청서 해시를 다시 비교한다. 비교와 저장은 원자적으로 해야 한다.
- **예산**: 이벤트마다 `ExecutionBudget()`을 새로 만든다(`budget_factory`).

### 여름님 (데이터 · 도메인)
검색 결과 한 행은 아래 모양이다. 형식이 틀린 행은 버리고 사유를 남긴다.

```
{"id", "text", "document_id", "version", "effective_from": "YYYY-MM-DD",
 "effective_until"(선택), "repealed"(선택), "claims": [...], "contradicts": [...], "applies_to": ["prepaid_pass", ...]}
```

- 어댑터는 `from_search_results`다.
- 근거 유형 이름: `closure_fact`, `refund_basis`, `suspension_fact`, `remedy_basis`, `succession_terms`, `installment_defense`
- 인용 선택기는 `(source_id, 원문 인용, 근거 유형)` 세 값을 돌려준다. 모델을 쓰는 경우 `token_ceiling`과 `last_tokens`로 토큰을 보고한다.
- 서비스 S01이 실패하는 원인(검증된 인용 0건)이 바로 이 연결이다.

### 수아님 (UX/UI)
- HOLD `execution_failed`일 때는 체크리스트 문구를 그대로 보여 준다(예: "다시 시도해 주세요"). 이때 요청서 버튼을 띄우지 않는다.
- ACTION 기한 알림에는 `tone_reason` 한 줄을 보여 준다.
- 근거 확인 실패(`grounding.failures`)는 사용자에게 사유 코드를 보이지 않는다. "근거를 다시 확인해 주세요"로 표시한다.
- 서비스 평가에서 `browser_action` 12건이 화면 연결 대기로 차단돼 있다.

## 5. 통합 테스트 계획 및 결과표

**계획**: 최신 팀 PR을 로컬에서 병합 → backend · ruff · 프론트 빌드 → 계약 검사 → 서비스 93건 stub 실행 → 차단 원인 자동 집계.

**결과 (12/17, 로컬)**: 병합 기준 #17 3e1602c(#14 포함) · #19 9d764e7(#16 포함) · #15 a69b315 · #18 · #20 · #21

| 검사 | 결과 | 상태 |
|---|---|---|
| 병합 충돌 | 0 | 독립 검증 |
| backend 테스트 | 415 passed, 57 subtests | 독립 검증 |
| ruff · format | 통과 | 독립 검증 |
| 프론트 lint · build | 통과 | 독립 검증 |
| #19 기한 점검 + #20 정책 | 6/6 | 독립 검증 |
| #16 스키마 + 완료 판정 | 6/6 | 독립 검증 |
| 서비스 93건 (stub API) | 실행 22건 중 19 통과 · 3 실패, 차단 71. 전체 acceptance `failed`(종료 코드 1). 종료 코드: 0은 전부 통과, 1은 실패, 3은 차단만 남음 | 서비스 통합 미완료 |
| └ 실패 | S01 검증 인용 0건(RAG 미연결), S09-B · C 판정(stub 분류기) | 외부 의존 |
| └ 차단 원인 (중복 집계) | `loan_api` 53, `deadline_tick` 27, `submit_loan_message` 16, `record_repayment` 13, `browser_action` 12, 기타 | 외부 의존 |
| └ 필수 안전 케이스 | 실패 0건, 차단 26건 | 외부 의존 |

다시 실행하는 법: `cd docs/pm && python stub_pack_runner.py --backend ../../backend` (병합된 상태에서). 결과의 `blockers` 항목이 위 표를 자동으로 만든다.

**근거 검증의 한계**: 단어 · 메타데이터 규칙이라 법적 의미를 이해하지 못한다. 합성 코퍼스에서 통과했다는 것은 '규칙과 일치한다'는 뜻이다(`assurance: rules_only`). 실제 코퍼스 연결과 주석 검토 전에는 의미 검증이나 법적 정확성을 완료로 보지 않는다. LIVE 파이프라인 평가도 합성 코퍼스로 근거를 확인하므로, 보고서에 `corpus: synthetic`로 표시한다.

## 6. 성능 평가 보고서

| 평가 | 결과 | 상태 |
|---|---|---|
| 독립 정책 그래프 (결정형) | 46/46, 개인화 비교 묶음 5/5, P50 0.88ms · P95 1.10ms, 모델 · 토큰 0 (모델을 부르지 않음) | 독립 검증 |
| 분류 (실제 모델, 54건: 개발 38 + 별도 평가 16) | 미측정 | 외부 의존 (키) |
| 공지 파이프라인 (실제 모델, 20건) vs Single-call | 미측정 | 외부 의존 (키) |
| 정책 Single-call (46건) | 미측정 | 외부 의존 (키) |
| 반복 실행 편차 · LangSmith Run ID | 미측정 | 외부 의존 (키) |

목표 기준(아래 품질 게이트로 자동 판정, 하나라도 미달이면 실패):
- 분류 · 파이프라인 정확도 95% 이상
- 필수 안전: 불필요한 ACTION 0, 필요한 ACTION 누락 0, 인젝션 신뢰 0, 정책 100%, 개인화 비교 묶음 100%
- 실행 오류율 5% 이하(에이전트 · Single-call 각각)
- 공식 실행(`--official`)은 `--trace --verify-runs`가 필수다. 커밋을 알고 작업 트리가 깨끗해야 하며, 평가한 모든 행에 Run ID가 있고 전부 조회되어야 한다

## 7. 실패 사례와 개선 전후 (실제로 발견하고 고친 것)

| 문제 | 개선 전 | 개선 후 | 증거 |
|---|---|---|---|
| 하위 에이전트가 실행 예산 밖에서 동작 | 호출 3회 · 토큰 30으로 집계(하위 호출 누락) | 4회 · 45 | `test_subagent_delegation_is_inside_the_run_budget` |
| 토큰 상한 계산에 제공자 카운터 사용 | OpenAI는 실행 중 토크나이저를 내려받고, Anthropic은 호출마다 유료 API를 한 번 더 부름. 제한된 네트워크에서는 전부 실패 | 로컬 UTF-8 바이트 상한(네트워크 0) | `test_personal_provider_compat.py` |
| TypeError가 권한 오류처럼 전파 | 예외로 서비스 중단 | HOLD `execution_failed` | `test_only_authorization_errors_raise_through_host_entry` |
| 같은 인용문 · 같은 문서로 근거 수 충족 | 출처 ID만 다르면 통과 | 문서 수 기준, 중복 금지 | `test_citation_counts_documents_not_clauses` |
| 관련 없는 문서 3건으로 근거 충족 | 통과 가능 | 근거 유형 · 적용 대상 · 단어 일치로 차단 | `test_three_irrelevant_documents_cannot_ground` |
| 원문은 맞지만 해석이 틀린 인용 | 통과 가능 | 부정 표현이 있으면 실패 | `test_right_text_wrong_reading_fails` |
| 기한 경과 사유 오표기 | `not_deadline_yet` | `deadline_passed` | `test_overdue_is_silent_never_a_late_reminder` |
| Single-call 비교 조건 불리 | 출력 필드 3개 · 다른 판정 함수 | Plan 전체 필드 · 같은 정책 문서 · 같은 판정 함수 | `test_single_call_has_same_inputs_policy_and_scope_as_agent` |

실제 모델에서 개선 전후를 비교하는 방법: `--compare 이전결과.json`. 픽스처가 같을 때만 비교하고, 다르면 비교를 거부한다.

## 8. LIVE 실행 가이드 (Windows PowerShell)

현재 상태: 이 작업 환경에는 OpenAI · Anthropic · LangSmith 키가 없다. LIVE는 미측정이다. 키 없이 할 수 있는 확인은 모두 마쳤다. `--dry-run`으로 환경 · 호출량 · 픽스처 해시를 확인하고, 품질 게이트와 보고서는 테스트 대역으로 검증했다.

```powershell
git fetch origin; git checkout feat/pm-personal-agent; git pull
cd backend
uv sync
$env:OPENAI_API_KEY = "<키>"          # 커밋 · 채팅에 붙여 넣지 말 것
$env:LANGSMITH_API_KEY = "<키>"       # 선택: Run ID가 필요하면
$env:LANGSMITH_PROJECT = "yaksokssi-eval"
$env:PYTHONPATH = "."
# 모델: 서비스 설정(app/config.py openai_model)과 같은 gpt-6-luna. 단계마다 비용 상한 5달러(--max-cost-usd).
# 1) 준비 확인 (모델 호출 없음, 종료 코드 0이면 준비 완료)
uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --representative --dry-run
# 2) 대표 5건 (최악 약 0.03달러) -> 결과 확인 후 다음 단계
uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --representative --trace --out ..\docs\pm\runs\live_step1.json
# 3) 필수 안전성 14건 (정책 수준, 최악 약 0.05달러)
uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --safety --trace --out ..\docs\pm\runs\live_step2.json
# 4) 전체 1회 (최악 약 0.71달러, 게이트 판정)
uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --trace --verify-runs --official --out ..\docs\pm\runs\personal_live_r1.json
# 5) 추가 반복 3회 (최악 약 2.14달러, 작업 트리가 깨끗해야 통과)
uv run python scripts/run_personal_live_eval.py --model openai:gpt-6-luna --price-per-mtok IN,OUT --trace --verify-runs --official --repeat 3 --out ..\docs\pm\runs\personal_live.json
# 3) 제출용 보고서
uv run python scripts/personal_report.py ..\docs\pm\runs\personal_live.json > ..\docs\pm\runs\personal_live.md
```

**호출량과 비용**: dry-run의 `planned_calls`에 실행 1회 기준 호출 수 상한이 나온다.

| 구분 | 호출 수 상한 |
|---|---|
| 분류 (재시도 포함) | 108 |
| 파이프라인 에이전트 (재시도 포함) | 40 |
| 파이프라인 Single-call | 20 |
| 정책 Single-call | 46 |

4단계를 모두 돌려도 최악 비용은 약 2.94달러다(단가: 입력 0.15달러, 출력 0.60달러 / 100만 토큰, OpenAI 모델 페이지 2026-12-16 기준, 이 모델은 지원 종료 예정 표시). 실행 전 최악 비용이 상한을 넘으면 종료 코드 2로 호출 없이 멈추고, 실행 중 다음 호출이 상한을 넘을 수 있으면 `stopped_by_cost_cap`을 남기고 멈춘다. 입력 토큰 상한은 약 18.6만이다(UTF-8 바이트 기준이라 실제보다 크다). 출력은 호출당 최대 512토큰이다. 비용은 `(입력 토큰 × 입력 단가) + (출력 토큰 × 출력 단가)`를 모델 제공자 가격표로 계산한다. 실제 사용량은 보고서의 `input_tokens` · `output_tokens`(콜백으로 계측, 보고되지 않으면 null)에서 확인한다.

**실패하면 이렇게 복구한다**

| 종료 코드 | 뜻 | 할 일 |
|---|---|---|
| 2 | 준비 안 됨 | `environment`에서 패키지와 키 확인 |
| 1 | 품질 게이트 미달 | 보고서 `gates`와 `failures.confusion`을 보고 원인을 고친 뒤 `--compare`로 다시 실행 |

- 단계 오류(`error_type`): 네트워크나 키 문제. 같은 명령으로 다시 실행한다. 자동 재시도는 형식 오류 1회만 한다.
- `official_provenance` 실패: 커밋하지 않은 변경을 정리하고 다시 실행한다.
- `official_langsmith_runs` 실패: 프로젝트 이름과 키 권한을 확인한다.

## 9. 제출 체크리스트

`SUBMISSION_KIT.md` 1장의 표를 따른다. 이번에 아래 두 항목을 추가했다.
- '수치에 Run ID · 커밋 · 모드가 붙어 있음'은 `personal_report.py`가 만든 보고서로 확인한다.
- 필수 안전 실패가 하나라도 있으면 제출하지 않는다(`mandatory_safety_failures`가 비어 있어야 함).

## Latest verified evidence (12/17)

#20 `444f42b`: CI 49951367492, 324 backend tests and 57 subtests passed; synthetic legal counterexamples 16/16. #18 `580d28e`: CI 49951121409 / 49951121374 / 49951121482 passed; backend 117, pinned integration 478 + 57 subtests. The 478 snapshot excludes #20 444f42b; refreshed integration passed 495 tests and 57 subtests (CI 49952396000, PM head 36988d45). Earlier counts 221/415 are historical, not current. LIVE and full service acceptance remain unverified.
