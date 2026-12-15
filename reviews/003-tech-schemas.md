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

---

## 결론
