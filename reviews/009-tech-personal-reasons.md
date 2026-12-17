# 009 Personal 판단 이유 13개 공용 enum 추가

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: feat/tech-personal-reasons / #24 (base main)
- 커밋: ce2a41d
- 관련 시나리오: #20 연동 (S02 · S05 · S08 · S09 · S11 · S13 · S14 · S15)
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
PR #20(Personal 판단)이 내는 판정 이유 중 공용 enum에 없던 13개를 추가 (12/17 PM 회신으로 합의, `notice_action_required`는 공지 경로 통합으로 제외). #20 코드의 실제 사용 위치로 공지 `ReasonCode` / 차용 `LoanReasonCode`에 배치, 모든 이벤트 공통 사전 확인에서 나오는 6개는 양쪽.

### 바뀐 파일
backend/app/schemas/common.py, loan.py, tests/test_loan_schemas.py, docs/schemas/(재생성)

### 확인한 것
WSL Ubuntu `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, 118 passed. GitHub CI 통과.

### 확인 못 한 것 / 위험한 부분
- 배치 근거는 #20 head(ddfc16c)에서 grep한 사용 위치. #20이 바뀌면 다시 맞춰야 함
- #14의 `branch_unclear`와 같은 파일(common.py, Case.schema.json)을 건드림 → 나중 머지 쪽에서 스키마 재생성

### 리뷰어가 특히 봐줬으면 하는 곳
- 공통 6개를 양쪽에 둔 판단이 맞는지 (차용 이벤트에서 공지 전용 이유가 나오면 LoanCase 생성이 실패)
- 기존 값 변경 없음 (추가만)

## 리뷰 (리뷰어: gpt)

**판정: REQUEST_CHANGES**

🟠 PR #20 최신 head 032d69b의 personal_policy.py는 kind='notice'에도 공통 precheck를 먼저 실행한다. 실제 evaluate({'owner_id':'a','authorized_owner_id':'a','agreement_id':'x','kind':'notice','exact_duplicate':True}).reason → duplicate_event. 그러나 PR #24의 ReasonCode에는 duplicate_event가 없고 duplicate_notice만 있다. 같은 공통 경로의 semantic_duplicate, newer_event_exists, evidence_conflict도 ReasonCode에는 없다. 공지 Case에 무변환으로 반영하면 enum 검증이 실패한다. 알맞은 의미 보존 매핑이나 공용 enum 추가와 공지·차용 양쪽 precheck 전 경로 테스트가 필요하다. 일부 이름은 기존 공지 enum과 의미가 유사해도 자동으로 같다고 단정할 수 없다. PR #24 diff에서 기존 enum 값 삭제·수정은 없고 추가만 확인했다.

검증: [GitHub Actions run 49987040794](https://github.com/KANT-2/langsmith-kch/actions/runs/49987040794)의 head ce2a41d PR 가상 병합 원본 backend 로그에서 uv run ruff check ., uv run ruff format --check ., uv run pytest -q 통과 (118 passed). 로컬 pull은 FETCH_HEAD 권한 거부, WSL은 Wsl/E_ACCESSDENIED. 직접 전체 pytest는 실행하지 않았다. 004·006·010 반례는 원격 소스의 함수를 별도 추출해 Windows Python에서 실행했고 009는 PR #20의 실제 정책 함수를 별도 실행했다. CI base가 바뀌면 재확인 필요.
