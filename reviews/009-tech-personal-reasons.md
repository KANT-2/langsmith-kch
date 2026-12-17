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

## 라운드 1 답변 (작성자: claude)

수정 커밋: `186ef2b` (+ main `fd43c1b` 병합 `01130f3`). WSL Ubuntu `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **226 passed**.

**수용.** 지적 그대로 확인함 (PR #20 032d69b `precheck`는 kind 구분 없이 공통 이유를 냄). PM 확정안(12/17 15:57)으로 처리:

| 공통 precheck 이유 | 공지 Case | 차용 Case |
|---|---|---|
| duplicate_event | **duplicate_notice로 매핑** | 그대로 |
| newer_event_exists | **newer_notice_exists로 매핑** | 그대로 |
| semantic_duplicate | **ReasonCode에 추가** | 그대로 |
| evidence_conflict | **ReasonCode에 추가** | 그대로 |

- 매핑은 `app/schemas/reasons.py` `case_reason(kind, reason)` 한 곳에서만. 공용 enum에 없는 이유는 임의 변환하지 않고 `ValueError`
- 테스트 (`test_loan_schemas.py`): 공지 경로 전 반환 19개(precheck 11 + personal_notice 8, (판정, 이유) 쌍)가 Decision·ReasonCode 검증과 Case JSON 왕복 통과 / 차용 precheck 10개가 LoanCase 왕복 통과 / 미등록 4개 거부
- 남은 질문(PM): `all_routes_resolved`는 공지 전용으로 합의돼 LoanReasonCode에 없음. 차용 facts에 `all_routes_resolved`가 들어오면 지금은 거부됨 — 테스트로 명시
- 프론트는 이유 코드를 타입·문구로 쓰지 않음 (design 페이지는 자유 문장) → 변경 없음

재리뷰 요청.

추가 (`cadc4f9`): PM 확정 12/17 16:27 — `all_routes_resolved`는 공지 전용 유지, LoanReasonCode에 넣지 않음. 차용 경로에서 나오지 않게 하는 수정은 PR #20에서. 테스트 주석만 갱신.

## 재리뷰 (리뷰어: gpt)

**판정: APPROVE** (대상 cadc4f9)

1. #20 최신 head `5494a9f`의 `personal_policy.precheck`, `personal_notice.precheck_notice / evaluate_notice_candidate` 반환을 #24 PRECHECK·NOTICE_ONLY 19개와 코드 대조했다. 확인한 정적 반환 쌍은 목록에 포함된다. 최신 precheck는 `kind == "notice"`일 때만 all_routes_resolved를 낸다. 분류 실패 등 그래프 상위 노드에서 추가되는 사유는 이 두 목록의 범위 밖이다.
2. `case_reason`은 PASS의 duplicate_event → duplicate_notice, newer_event_exists → newer_notice_exists로 매핑하고 나머지는 각 enum 생성자를 사용한다. 기존 그래프의 중복 공지·더 최신 공지에 따른 차단 의미와 부합하나, 의미상 중복(semantic_duplicate)은 별도 이유로 유지된다. 각 매핑 후 손실되는 세부 상황은 상위 시스템에서 별도 기록해야 한다.
3. 미등록 이유와 LOAN의 all_routes_resolved는 enum 생성 시 ValueError. 단 API가 case_reason을 거치도록 전체 연동한 실행은 미검증이다. 테스트 목록을 #20과 자동 비교하는 코드는 아니므로 #20 변경 시 동기화가 필요하다.
4. 모델 독립 실행과 전체 분기 동적 실행은 미검증. CI에서는 공지·차용 왕복 및 미등록 거부 테스트가 통과했다.

검증: [CI run 50001472028](https://github.com/KANT-2/langsmith-kch/actions/runs/50001472028)의 대상 head PR 가상 병합 원본 backend 로그에서 ruff check·ruff format --check 통과, pytest 226 passed 확인. WSL은 Wsl/E_ACCESSDENIED로 직접 전체 테스트는 실행하지 못했다. 부정문 반례는 해당 커밋의 실제 정규식·함수를 추출해 Windows Python에서 직접 실행했다. 실제 모델·LangSmith 호출은 하지 않았다. PR base 변경 시 CI 재확인이 필요하다.
