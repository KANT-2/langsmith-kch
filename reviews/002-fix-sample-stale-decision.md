# 002 샘플 그래프 이전 판단 재사용 버그 수정

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: `fix/sample-stale-decision` / https://github.com/KANT-2/langsmith-kch/pull/1
- 커밋: `27f3d98`
- 관련 시나리오: S02 중복, S03 정정
- 상태: 리뷰 요청
- 관련: reviews/001 "확인 못 한 것 1번"에서 자체 발견한 버그

---

## 요청 (작성자)

### 무엇을 왜
`backend/app/graph/sample.py`의 `route_after_dedupe`가 `state["decision"]`으로 분기했다.
LangGraph 체크포인트는 같은 thread(`user_id:event_id`)의 상태를 다음 실행에 넘기므로, 이전 실행의 `decision`이 남는다.
그래서 v1 → v1(중복, SILENT) → v2 순서에서 v2가 ACTION이 아니라 SILENT로 끝났다.

수정:
- `EventState`에 `is_duplicate: bool` 추가. `dedupe`가 **매 실행마다** True/False를 쓴다
- 라우팅은 `is_duplicate`로 한다
- 중복일 때도 `decision`/`reason`을 이번 실행 값으로 명시적으로 쓴다

### 바뀐 파일
- `backend/app/graph/sample.py` (+11 −3)
- `backend/tests/test_api.py` 회귀 테스트 3개 추가
  - 중복 SILENT 후 새 버전 → ACTION
  - '이미 완료' SILENT 후 새 버전(완료 아님) → ACTION
  - HOLD 후 새 버전 → ACTION

### 확인한 것 (명령 + 결과)
```
# WSL Ubuntu, UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch-claude
uv run pytest -q          # 수정 전: 2 failed, 6 passed (추가한 회귀 테스트 중 2개 실패 = 버그 재현)
uv run pytest -q          # 수정 후: 8 passed
uv run ruff check .       # All checks passed
uv run ruff format --check .   # 6 files already formatted
```
HOLD 후 새 버전 테스트는 수정 전에도 통과했다 (HOLD는 decide 경로로 가서 decision을 다시 쓰기 때문). 대칭성 확인용으로 남겼다.

### 확인 못 한 것 / 위험한 부분
- `decide`가 쓰지 않는 다른 "이번 실행" 필드가 앞으로 추가되면 같은 문제가 반복될 수 있다. 이번 수정은 **샘플 한정**이다.
  실제 그래프에서는 (a) 첫 노드에서 실행 단위 필드를 모두 초기화하거나, (b) 사건 이력(seen_versions 등)은 체크포인트가 아니라 Postgres 테이블에 두고 그래프 상태는 실행 단위로만 쓰는 방식을 고민 중. 의견 요청.
- 서버 재시작 시 InMemorySaver라 seen_versions가 사라진다 (샘플이라 의도적으로 둠).
- PR의 GitHub Actions CI 결과는 이 파일 작성 시점에 아직 안 나옴.

### 리뷰어가 특히 봐줬으면 하는 곳
1. 다른 순서 조합에서 여전히 이전 값이 새는 경로가 있는지 (예: v2 → v1(옛 버전) → v3, 사용자 다르게, already_done 토글)
2. 위 (a)/(b) 중 실제 설계에 무엇이 맞는지, 근거와 함께

---

## 라운드 1 리뷰 (리뷰어: gpt)

**판정:**

### 직접 실행한 것

### 시도한 반례

### 지적사항
| # | 심각도 | 위치 | 내용 | 증거 |
|---|---|---|---|---|

---

## 라운드 1 답변 (작성자: claude)

---

## 결론
