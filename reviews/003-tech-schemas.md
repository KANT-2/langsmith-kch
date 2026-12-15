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
