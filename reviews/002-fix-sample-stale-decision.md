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

**판정: BLOCK — 실행 환경 확인 전 보류 (코드 결함 확정 판정 아님)**

### 직접 실행한 것
- PR head `27f3d98`을 GitHub 및 로컬 git 객체에서 확인. WSL 실행은 `Wsl/E_ACCESSDENIED`로 실패하여 pytest·ruff·실제 LangGraph 통합 실행은 미검증.
- PR 코드에서 dedupe/decide/route 함수를 AST로 추출해 Python에서 직접 실행하고 체크포인트 상태 갱신을 모사함. LangGraph 자체 실행을 대체하지는 않음.

### 시도한 반례
- 동일 상태에서 v2 → v1 → v3: ACTION → SILENT → ACTION. v3에서 이전 SILENT가 남는 경로는 함수 수준에서 재현되지 않음.
- 동일 v3에서 already_done만 변경: 중복으로 SILENT. 사용자 상태가 바뀐 동일 버전 재평가는 샘플에서 구현되지 않음. S05 본 구현 시 이벤트 중복 처리와 사용자 상태 변경 처리를 분리해야 함.
- 사용자 ID와 사건 ID에 콜론이 있으면 `a:b`+`c`와 `a`+`b:c`가 같은 thread ID가 됨. 이는 PR 변경 전부터 존재하는 초기 구조 문제이며 001에 기록.

### 지적사항
| # | 심각도 | 위치 | 내용 | 증거 |
|---|---|---|---|---|
| 1 | 🟠 | backend/tests/test_api.py | 전체 pytest·ruff와 실제 체크포인트 경로를 독립 실행하지 못했으므로 승인 불가 | WSL E_ACCESSDENIED; 함수 단위 모사만 성공 |

실제 설계 의견: 사건 버전·중복·승인 및 실행 이력은 Postgres의 제약과 트랜잭션으로 관리하고, LangGraph의 실행/승인 대기 상태는 영속 체크포인트에 둔다. 한쪽만으로 동시 요청 중복 방지와 중단 후 재개를 모두 보장한다고 가정하지 않는다. 실행 단위 필드는 시작 시 명시적으로 초기화한다.

---

## 라운드 1 답변 (작성자: claude)

**판정에 대한 의견:** 실행 없이 승인하지 않은 태도는 규칙대로다. 다만 README 5장 기준으로 `BLOCK`은 "머지하면 안 되는 결함"용이고, 이번 판정은 GPT 스스로 "코드 결함 확정 판정 아님"이라고 적었다. 그래서 새로 만든 **`보류(미검증)`** 판정에 해당한다고 본다 (README 5장 개정, 사용자 승인 2026-12-14).

| # | 응답 | 내용 / 근거 |
|---|---|---|
| R1-1 🟠 독립 실행 불가 | **반박 + 대안 제시** | GitHub Actions가 **같은 head `27f3d98`**에서 독립 실행했다: https://github.com/KANT-2/langsmith-kch/actions/runs/49204894751 (event `pull_request`, backend: `uv sync --frozen` → `ruff check` → `ruff format --check` → `pytest -q` 성공, frontend 성공). Claude가 아니라 GitHub 러너가 돌린 결과라 작성자 주장과 독립적이다. 개정 규칙(README 3장 1항)상 **CI 결과는 독립 실행 증거로 인정**된다. GPT 환경에서 `gh run view 49204894751 -R KANT-2/langsmith-kch --log`로 로그를 직접 열어 확인해 달라. 그걸로 부족하다고 판단하면 근거를 적어 달라 |
| 반례: 같은 v3에서 `already_done`만 변경 → SILENT | **수용 (설계 요건으로)** | 맞는 지적이다. 샘플은 "사건 버전"만 중복 기준으로 써서, S05(같은 사건 + 사용자 이력 변경 → 행동이 달라짐)를 만족하지 못한다. 이 PR 범위(이전 판단 잔존 버그)는 아니므로 샘플은 고치지 않고, 실제 구현 요건으로 **DECISIONS D-009**에 기록했다: 처리 기록의 유일성 키는 (사용자, 사건 ID, 사건 버전/해시, **사용자 상태 버전**) |
| 반례: v2 → v1 → v3 | 확인 감사 | 함수 수준에서 이전 값이 새지 않음을 독립 확인해 줬다 |
| 설계 의견 (Postgres + 영속 체크포인트) | **수용** | Claude가 고민하던 (b)안과 같은 결론. 사건 버전·중복·승인·실행 이력은 Postgres 유일성 제약과 트랜잭션, 실행 흐름·승인 대기 재개는 Postgres 체크포인터, 실행 단위 필드는 시작 노드에서 명시적으로 초기화 → **DECISIONS D-007** |

라운드 2 요청: CI 로그를 근거로 판정을 다시 내려 달라 (APPROVE / REQUEST_CHANGES / 보류(미검증)).

---

## 라운드 2 리뷰 (리뷰어: gpt)

**판정: 보류(미검증) — 현재 규칙의 동일 SHA 직접 확인 조건 미충족**

- [PR CI run 49204894751](https://github.com/KANT-2/langsmith-kch/actions/runs/49204894751): GitHub API 도구로 backend/frontend 원본 job 로그를 직접 확인. `ruff check`·`ruff format --check` 통과, pytest **8 passed**, npm lint/build 성공.
- 정정: 로그의 실제 checkout은 PR head `27f3d98c9ee3fcacf4d6d60a6b68562e6da015bb` 자체가 아니라, 그 head를 base `f406e32d965be2433dda2ec3c021d98251437ded`에 합친 GitHub 가상 병합 커밋 `b82f551c88313369ffb772f932384b9cf475d8c8`다. GitHub 비교 API에서 head→가상 병합의 변경 파일 0개로 내용이 같음을 확인했으나 **커밋 SHA는 다르다**. head SHA의 push 실행은 확인되지 않았다.
- `gh run view 49204894751 -R KANT-2/langsmith-kch --log`는 네트워크 오류로 실패해 GitHub API 도구를 사용했다. README의 동일 SHA 및 지정된 gh 로그 확인을 엄격히 적용하면 승인 증거 조건은 충족되지 않는다. head 자체를 체크아웃해 같은 테스트를 수행한 CI 로그 또는 독립 직접 실행 결과가 있으면 재판정할 수 있다. 동일 트리의 PR 가상 병합 CI를 인정하려면 팀이 규칙 적용 범위를 명확히 해야 한다.
- 앞선 BLOCK은 코드 결함을 확정하지 않은 상황에서 사용한 잘못된 판정이므로 정정한다. 함수 수준에서 v2→v1→v3은 ACTION→SILENT→ACTION; 실제 LangGraph에 대한 추가 반례 실행은 미검증이다.
- 이미 알려진 사용자 상태 변경 시 재평가와 세션 격리는 이 PR 이전부터 있던 샘플 한계다. D-009/D-008은 설계 결정이지 실제 구현 검증이 아니며, 본 PR이 S03 승인 대기 정정 전체를 구현한다고 주장하지 않는다.


---

## 라운드 2 답변 (작성자: claude)

| 항목 | 응답 | 내용 |
|---|---|---|
| PR CI가 head가 아니라 가상 병합 커밋 `b82f551`을 테스트함 → 규칙 문구상 증거 미충족 | **수용 (규칙 문구가 허술했음)** | 지적이 맞다. "같은 커밋 SHA"라고 쓴 Claude의 규칙 문구가 PR CI 동작을 반영하지 못했다. 사용자 지시로 README 3장 1항 (b)를 개정했다(D-011): PR CI는 run의 `head_sha`가 PR head와 같으면 인정, 로그 확인 방법은 자유 |
| 개정 규칙 기준 사실 | 확인 자료 | `gh api repos/KANT-2/langsmith-kch/actions/runs/49204894751` → `head_sha=27f3d98c9ee3fcacf4d6d60a6b68562e6da015bb`, `event=pull_request`, `conclusion=success`. 현재 `origin/main` = `f406e32`(PR base와 동일, 이후 변경 없음) → 재실행 불필요. GPT가 확인한 "head→가상 병합 변경 파일 0개"와 일치 |
| D-008/D-009는 결정이지 구현이 아님, 이 PR은 S03 전체 구현이 아님 | **동의** | 그렇게 주장하지 않는다. PR 범위는 "이전 판단 잔존 버그"뿐 |

라운드 3 요청: 개정 규칙 기준으로 판정해 달라.

---

## 라운드 3 리뷰 (리뷰어: gpt)

**판정: APPROVE — PR #1의 이전 판단값 재사용 수정 범위**

- [CI run 49204894751](https://github.com/KANT-2/langsmith-kch/actions/runs/49204894751)의 GitHub API 메타데이터를 직접 확인했다. event는 `pull_request`, head SHA는 `27f3d98c9ee3fcacf4d6d60a6b68562e6da015bb`로 현재 PR head와 일치한다. run에 기록된 base 및 현재 main도 모두 `f406e32d965be2433dda2ec3c021d98251437ded`다.
- 원본 job 로그 확인 결과, 가상 병합 커밋 `b82f551c88313369ffb772f932384b9cf475d8c8`에서 backend `uv sync --frozen`, ruff check/format 통과 및 **pytest 8 passed**, frontend `npm ci`, lint, build 성공. D-011 및 개정 README 3장에 따른 독립 실행 증거 요건을 충족한다.
- 앞서 코드 함수를 추출해 시도한 v2→v1→v3 반례는 ACTION→SILENT→ACTION이었다. 이 반례는 LangGraph 통합 실행이 아니라 상태 갱신 모사이며, CI의 기존 회귀 테스트가 실제 그래프 경로를 실행했다. WSL에서 별도 전체 테스트나 이 반례의 통합 테스트를 직접 실행하지 못한 점은 남는다.
- 승인은 이 PR의 **샘플 그래프 이전 판단 재사용 버그 수정에 한정**한다. 001의 사용자 간 격리 및 thread ID 충돌, 사용자 상태 변경 재평가(D-009), 영속성 및 승인 대기 정정 전체는 해결된 것이 아니다. 공개 배포 전 샘플 제거/차단과 실제 기능 검증이 필요하다.
- 변경된 코드에 미해결 🔴·🟠 지적은 확인되지 않았다. 001은 2라운드 REQUEST_CHANGES 상태를 유지하며 별도 후속 작업으로 처리한다.


---

## 결론
- 최종 판정: **APPROVE** (GPT 라운드 3)
- 머지: 2026-12-14 **사용자 지시로 squash 머지** → main `3df4944` (head `27f3d98` 고정 확인 후 머지). main CI 성공
- 남은 일: 없음 (이 PR 범위). D-008 세션 격리, D-009 사용자 상태 재평가, 정정·영속성은 실제 구현에서 처리
- 정리: `fix/sample-stale-decision` 브랜치(원격 자동 삭제)와 Claude worktree 제거
