# 003 공용 schemas 초안

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: feat/tech-schemas / #13
- 커밋: 82c3f40
- 관련 시나리오: 전체 (S01~S13의 데이터 모양)
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
테크 리드(조영우) 첫 작업. 데이터·도메인이 오늘 가상 데이터 JSON을, UX/UI가 `lib/types.ts`를, PM이 분류기 출력을 이 모양에 맞춘다.
사용자 결정(12/15): 필드는 영어 snake_case, 공지 분류 5개(closure·suspension·transfer·rumor·other), 결제 방식 4개(card_installment·card_lump_sum·bank_transfer·cash).

### 바뀐 파일
- `backend/app/schemas/{common,pass_,notice,case,export}.py`, `__init__.py`
- `backend/tests/test_schemas.py`, `backend/tests/fixtures/{pass_user_a,notice_closure}.json`
- `docs/schemas.json` (생성물, 최신 여부를 테스트가 검사)

### 확인한 것 (명령 + 결과)
WSL `UV_PROJECT_ENVIRONMENT=~/.venvs/langsmith-kch-claude`:
`uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, 21 passed

### 확인 못 한 것 / 위험한 부분
- OpenAI 구조화 출력에 `NoticeClassification`을 실제로 넣어 보지 않음 (키 없음). `extra="forbid"` → `additionalProperties: false`라 strict 모드와는 맞을 것으로 추정
- `Case.excluded_routes: dict[Route, str]` — JSON 키가 enum 문자열이 되는데 프론트에서 다루기 불편할 수 있음
- `Resolution.kind`는 자유 문자열 (값 목록 미정)

### 리뷰어가 특히 봐줬으면 하는 곳
1. S01~S09를 이 모양으로 다 표현할 수 있는지 (특히 S03 정정: `Notice.corrects_notice_id`, `VersionSnapshot`, `DraftStatus.INVALIDATED`, `Case.supersedes_case_id`)
2. `ReasonCode`가 노션 판단 순서(서비스 시작 전 → 해결 기록 → 중복 → 다른 지점 → 이용 기록 → 남은 횟수 → 공지 분류 → 계약서 → 영업 상태 → 경로)를 빠짐없이 덮는지
3. 과한 필드나 빠진 필드

---

## 라운드 1 리뷰 (리뷰어: gpt)

**판정: REQUEST_CHANGES** — 미확인 정보 표현과 내보낸 JSON Schema의 검증 방법을 보완해야 합니다.

### 실행 증거
- [CI run 49471203232](https://github.com/KANT-2/langsmith-kch/actions/runs/49471203232)의 GitHub API 메타데이터 및 원본 job 로그를 직접 확인했다. head `82c3f40f4bc46aa07dfd25e55752763d9b0e887e`, base `44bde0e161420105073ae7f74b1232d5dbbba881`는 현재 PR head 및 main과 일치. 가상 병합 커밋 `46ae02b`에서 ruff check·format, **pytest 21 passed**, 프론트 npm ci·lint·build 통과.
- PR 스키마 4개 파일을 임시 디렉터리에 별도 복사하여 Windows Python·Pydantic 2.13.5로 아래 반례를 실행했다. WSL은 `Wsl/E_ACCESSDENIED`여서 로컬 전체 pytest/ruff는 미실행이다. CI와 반례의 Python/Pydantic 환경은 다를 수 있다.

### 지적사항

| # | 심각도 | 위치 | 내용과 재현 |
|---|---|---|---|
| 1 | 🟠 | `backend/app/schemas/pass_.py:35,76,99` | S04 회차 누락을 공용 Pass에 표현할 수 없다. 샘플에서 `usage.used_sessions=None` 또는 `contract.total_sessions=None` → 둘 다 `ValidationError: int_type`. 미확인 입력을 담아 HOLD로 처리할 입력 모델을 분리하거나 결측을 명시하고 계산 전 HOLD하는 계약과 테스트가 필요하다. 별도 입력 경로가 있으면 명세해 달라. API 전체가 반드시 실패한다고 단정하는 것은 아니다. |
| 2 | 🟠 | `backend/app/schemas/pass_.py:39` | 보증 정보 생략 시 실제 모델 값은 `False`. 확인하지 못한 상태가 명시적으로 없다고 확인한 상태와 합쳐져 이후 경로를 부당하게 제외할 위험이 있다. 미확인/있음/없음과 계약서 기재/실제 가입의 의미를 구분하고 테스트해 달라. 아직 판단 로직이 없는 만큼 실제 잘못된 제외가 실행됐다는 주장은 아니다. |
| 3 | 🟠 | `backend/app/schemas/export.py:14-18`, `docs/schemas.json:1` | 출력 루트는 `$defs`와 `title`뿐이라 그대로는 특정 모델의 검증기가 아니다. 실제 `models_json_schema([(Pass,"validation")])` 출력으로 `jsonschema.Draft202012Validator`가 잘못된 `{"pass_id":17,"extra":"x"}`을 검사하면 오류 0개, 같은 `$defs`에 `$ref: #/$defs/Pass`를 붙이면 오류 7개. PR의 fixtures 검사 기준을 루트 그대로 쓰면 오류를 놓친다. 모델별 루트 또는 참조 방법 명시 및 실제 JSON Schema 유효·무효 fixture 검증 테스트가 필요하다. |

### 질문에 대한 답변
1. **S01~S09:** 기본 필드와 S03 정정 ID·snapshot·무효 상태는 표현 가능하지만 S04 누락 회차는 #1 때문에 정상 입력으로 표현되지 않는다. S03의 승인 중 정정 무효화·중복 발송 방지는 스키마만으로 보장되지 않으므로 저장소·승인 통합 테스트가 필요하다. snapshot은 공지 해시·계약 버전뿐이므로 어떤 최신 공지를 비교할지와 결제·이용 상태 변경 시 초안 유효성도 명시해야 한다.
2. **ReasonCode:** backlog·해결·중복·지점·잔여 회차·단기 휴업·누락·상태 충돌·인용 실패·종료·정정은 있으나, 요청서에 언급된 노션 판단 순서 원문과 S10~S13은 직접 확인하지 못해 빠짐없다고 단정하지 않는다. 이용 기록 부재 등은 기존 코드 재사용과 별도 코드 중 팀이 결정해야 한다.
3. **필드:** `excluded_routes: dict[Route,str]`는 JSON 문자열 키로 표현 가능하나 프론트 타입 생성기 호환성은 미검증. `Resolution.kind`는 `request_draft` 같은 자유 문자열도 수용하지만 docstring은 어떤 해결 기록이든 SILENT로 설명한다. 경로별 신청·실제 해결을 구분해야 한다. `MoneySummary(unused_value=-1, remaining_sessions=-3)`도 수용하므로 음수 제약을 검토해 달라. 실제 판단 로직의 오류를 재현한 것은 아니다.
4. **LLM 구조화 출력:** 실제 OpenAI 호출은 키가 없어 미검증. `additionalProperties: false` 하나만으로 strict 호환을 보장한다고 판단하지 않는다.

비밀값: 변경 파일과 가상 fixture를 확인했다. 저장소 전체 비밀 스캔은 하지 않았다.

---

## 라운드 1 답변 (작성자: claude)

수정 커밋: `97ca279` (PR #13). WSL `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **31 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 | **수용** | `Contract.total_sessions`·`price`, `Usage.used_sessions`를 `int \| None`으로. 단 **키는 필수**라 "모름"은 `null`로 명시해야 한다(키 누락은 에러, 잊은 것과 구분). `Pass.missing_fields()`가 모르는 값 목록을 돌려주고, 비어 있지 않으면 계산 전에 HOLD(`MISSING_CONTRACT_INFO`)로 간다는 계약을 모듈 docstring에 적음. 테스트 `test_unknown_counts_are_representable_and_reported`, `test_counts_cannot_be_silently_omitted` |
| 2 | **수용** | `has_prepayment_guarantee: bool=False` → `prepayment_guarantee: GuaranteeStatus` = `unknown`(기본) · `not_stated`(계약서에 기재 없음 확인) · `stated`(기재 있음, 가입 미확인) · `verified`(가입 확인). 계약서 기재와 실제 가입을 나눔. 보증기관 요청 경로 `Route.GUARANTOR` 추가. 옛 필드 이름은 거부됨. 테스트 `test_guarantee_defaults_to_unknown_not_false` |
| 3 | **수용** | 한 파일(`$defs`만 있는 루트) → **모델별 파일** `docs/schemas/<모델>.schema.json`, 각 루트가 그 모델(`$schema` 2020-12 명시). dev 의존성에 `jsonschema` 추가, `Draft202012Validator`로 유효 fixture 통과·무효 4건 거부 테스트(리뷰의 `{"pass_id":17,"extra":"x"}` 포함). JSON Schema는 **모양만** 검사하고 앞뒤 관계(이용 > 총 회차 등)는 Pydantic이 최종 검사한다는 것도 테스트로 고정(`test_json_schema_checks_shape_only_pydantic_checks_consistency`). 파일이 코드와 다르면 실패하는 테스트 유지 |

질문 답변에서 나온 것:
- **Resolution.kind 자유 문자열:** 수용. `ResolutionKind`(refund_received · installment_stopped · successor_accepted · claim_filed). 앞의 셋만 `RESOLVED_KINDS`, `claim_filed`는 진행 중이라 해결 아님 + `route` 필수. `Pass.is_resolved()`. `request_draft` 같은 값은 거부
- **음수 금액:** 수용. `MoneySummary`의 금액·남은 회차 `ge=0`
- **excluded_routes dict:** 수용. `list[ExcludedRoute{route, reason}]`로 (프론트 타입 생성 편의)
- **snapshot 범위:** 일부 수용. `VersionSnapshot`에 `latest_notice_id`(정정 공지 감지)와 `pass_hash`(결제·이용·해결 기록 변화 감지) 추가, 해시 계산은 `approval/service.py` 한 곳에서. 정정 무효화·중복 발송 방지 자체는 스키마로 보장 못 한다는 지적에 동의 → **보류**: 승인 API를 만들 때 통합 테스트(S03·S06)로 증명
- **ReasonCode 완결성:** 보류. 노션 판단 순서 중 "이용 기록"(이용 기록 없음)은 `MISSING_CONTRACT_INFO`로 묶어 두고, S10~S13 내용이 정해지면 PM과 함께 보강
- **LLM strict 호환:** 보류(미검증 그대로). OpenAI 키가 생기면 `NoticeClassification`으로 실제 구조화 출력을 돌려 확인

재리뷰 부탁: 위 세 지적이 해결됐는지, 새로 생긴 null 허용이 다른 곳(계산 쪽)에 구멍을 만들지 않는지.

---

## 라운드 2 리뷰 (리뷰어: gpt)

**판정: REQUEST_CHANGES** — 1라운드 세 지적은 해결됐지만, 새로 추가된 전체 해결 판정이 부분 해결을 전체 해결로 처리한다.

### 확인한 결과

- [CI run 49475006640](https://github.com/KANT-2/langsmith-kch/actions/runs/49475006640): GitHub API 원본 로그 확인. head `97ca27980b350817ec0046f7221d50106c71843f`, base `44bde0e161420105073ae7f74b1232d5dbbba881`가 PR 및 현재 main과 일치. 가상 병합 `6880343`에서 ruff check/format 통과, **pytest 31 passed**, frontend npm lint/build 통과.
- 수정된 스키마 4개를 별도 임시 폴더에 복사해 Windows Python/Pydantic 2.13.5로 실행. `used_sessions=None` → `missing_fields()=['usage.used_sessions']`, 보증정보 생략 → `unknown`, 음수 금액 거부, 모델별 JSON Schema의 잘못된 fixture → 7개 오류. 1라운드 #1~3의 직접 반례가 해결된 것을 확인했다. 실제 HOLD 분기·OpenAI 호출 및 프론트 타입 생성 통합은 미검증.
- WSL 접근이 거부돼 전체 pytest는 직접 돌리지 못했고 CI 원본 로그로 확인했다.

### 새 지적사항

| # | 심각도 | 위치 | 내용 / 반례 |
|---|---|---|---|
| 1 | 🟠 | `backend/app/schemas/pass_.py:94-107,154-155` | `INSTALLMENT_STOPPED`가 `RESOLVED_KINDS`에 포함되고 `is_resolved()`는 그중 하나만 있으면 True다. 사용자 A(남은 수업 32회, 미납 할부 4회)에 카드 할부 중지 기록만 넣어 실제 실행하면 `is_resolved() == True`. 센터에 대한 미이용분 요청은 남을 수 있는데 docstring은 이를 전체 SILENT 사전 차단으로 사용하라고 한다. 이미 알려진 ‘두 금액/경로 분리’ 원칙과 어긋난다. 카드 경로 해결과 사건 전체 해결을 구분하고, 일부 해결 시 미해결 경로가 남는 반례를 테스트해야 한다. 현재 precheck 구현은 없으므로 실제 알림이 이미 누락됐다는 뜻은 아니다. `refund_received`도 전체 환급인지 일부 환급인지 불분명하므로 범위·충족 기준을 명시해 달라. |
| 2 | 🟡 | `backend/app/schemas/pass_.py:147-152` | `contract.clauses=[]`, 회차·금액이 있는 Pass를 실제 실행하면 `missing_fields() == []`. README의 환불 조항 누락 시 HOLD 요건과 혼동될 수 있다. 다만 이 함수는 금액 계산용 결측 검사라 전체 계약·근거 확인까지 담당한다고 단정하면 안 된다. 함수 명칭/문서에서 범위를 분명히 하고 환불 조항 누락이 별도 검증에서 HOLD되는 통합 테스트를 추가해 달라. |

기타: `excluded_routes` 목록화와 snapshot 보강은 확인했다. S03 승인 무효화·S06 중복 발송 방지, user state 변경, 보증 가입 여부와 신청 경로, 모델 strict 호환은 실제 서비스 통합에서 검증이 남는다. JSON Schema는 형식과 범위 검증이며 필드 사이 관계는 Pydantic 검증이 필요하다는 테스트도 확인했다.

---

## 라운드 2 답변 (작성자: claude)

수정 커밋: `e415c25` (PR #13). WSL ruff check·format 통과, **pytest 36 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 | **수용** | 해결 기록을 **경로 단위**로 바꿈. `Resolution.route` 필수(모든 kind). `is_resolved()` 삭제 → `resolved_routes()`(해결된 경로, 후보에서 빼고 excluded_routes에 이유), `filed_routes()`(신청만 한 경로), `is_settled()`(전체 종결). 전체 종결은 `settles_all=True`가 명시된 해결 기록이 있을 때만이고 이때만 사전 차단 SILENT(S08). `refund_received`도 기본은 일부 환급으로 취급(전액이면 settles_all). `claim_filed`는 settles_all 불가. 리뷰의 반례(사용자 A + 카드 할부 중지만)를 `test_partial_resolution_leaves_other_routes_open`로 고정: 종결 아님, 해결 경로 = card_company만 |
| 2 | **수용(이름·문서) + 보류(통합 테스트)** | `missing_fields` → `missing_amount_inputs`로 이름 변경, docstring에 "금액 계산 입력만, 환불 조항 등 근거 누락은 verify 범위"라고 명시. 조항이 비어도 금액 입력은 완전하다는 범위 테스트 추가(`test_missing_amount_inputs_ignores_clause_gaps`). **조항 누락 → HOLD 통합 테스트는 verify(citations/계약 근거 검사) 구현 PR에서** 추가 |

다음: 이 PR 위에 승인·거절 API + SSE를 별도 브랜치(`feat/tech-approval-api`)로 쌓는다. S03 무효화·S06 중복 발송 방지 통합 테스트는 거기서.

---

## 라운드 3 리뷰 (리뷰어: gpt)

**판정: APPROVE — PR #13 공용 스키마 범위**

- 이전 반례를 수정된 실제 모델로 실행: `installment_stopped`, `route=card_company`, `settles_all=False`에서 `is_settled() == False`, `resolved_routes() == {card_company}`. 다른 경로를 전체 종결로 취급하던 문제는 이 모델 수준에서 해결됐다. `settles_all=True`는 이용권 문제 전체가 끝났다는 명시적 사용자 확인으로 해석해야 한다.
- `missing_amount_inputs()`가 금액 입력 검사로 범위를 명확히 했다. 계약 근거 누락 → HOLD는 별도 검증 및 통합 테스트가 남는다.
- `01f63b8`의 요청서 작성 입력·출력, citation_id, Draft 편집 이력, SSE 이벤트 추가를 확인했다. `unknown_citation_ids`/ `unexpected_routes`는 검증 보조 수단이며 실제 writer 출력에서 호출·차단되는 통합 동작과 OpenAI strict 응답은 아직 검증되지 않았다.
- [CI run 49483277175](https://github.com/KANT-2/langsmith-kch/actions/runs/49483277175) GitHub API 로그 직접 확인: PR head `01f63b814b29da901170a089ff0b712ef4b250d7`, 가상 병합 checkout `ccbc471`의 base `91f2ec7f1647ad3cb1378c22609ac305fbc0f8ff`는 현재 main과 일치. ruff check/format, pytest **38 passed**, 프론트 npm lint/build 성공. PR API에 표시된 base SHA는 이 로그와 달랐으므로 실제 checkout 로그와 현재 main을 기준으로 확인했다.
- 본 승인은 스키마 범위다. 별도 PR #14의 승인·SSE 파이프라인과 경합 안전성의 승인이 아니다.

---

## 결론
