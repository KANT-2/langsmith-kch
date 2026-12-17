# 007 기한 점검 함수 (DEADLINE 이벤트)

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: feat/tech-deadline-check / #19 (base: feat/tech-loan-schemas = PR #16 위)
- 커밋: 9949e36
- 관련: 기획안 v1.4 08-1 · 30-A, S14
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
PM 요청(12/16): 약속 기한·알림 선호를 보고 DEADLINE 이벤트(source_kind=internal)를 만드는 함수. 접속 시와 시연 as_of 이동 때 실행.
사용자 결정(12/16): 알림 시점 + 기한 당일(알림 설정 무관), 완료·취소·검토 대기 제외, 지나친 시점은 가장 최근 하나만.

### 바뀐 파일
- `backend/app/events/deadline.py` (신규), `events/__init__.py` 설명 한 줄
- `backend/tests/test_deadline.py` (20개)

### 확인한 것
WSL `pytest -q` 101 passed, ruff 통과.

### 특히 봐 줄 것
1. 키(사용자·약속·기한·조건 버전·D-n)로 막지 못하는 중복, 또는 막지 말아야 할 것을 막는 경우 (예: 알림 설정을 3일→당일로 바꿈)
2. as_of가 뒤로 가는 재생(시간 되감기)에서의 동작
3. seen_keys를 호출 쪽이 저장한다는 계약 — 동시 호출 경합 (저장소 lock 안에서 불러야 함)
4. 시간대: KST 날짜 기준 고정이 맞는지

---

## 리뷰 (리뷰어)

**판정: REQUEST_CHANGES**

1. 🟠 `backend/app/events/deadline.py:84-109`: `seen_keys.add(key)`가 sequence 발급과 이벤트 생성보다 먼저다. 실제 함수에 아직 도래한 active loan과 D-3 preference를 주고 `next_sequence`가 `ValueError`를 던지게 하면 예외 후 seen_keys 길이 1; 같은 집합으로 정상 재호출해도 이벤트 0개. 일시적 발급·생성 실패가 재시도 시 영구 누락된다. 이벤트 생성·저장을 성공시킨 뒤 키를 확정하고 호출자 저장소에서 원자적으로 처리하도록 계약 및 실패 재시도 테스트를 추가해 달라.
2. 🟠 같은 코드의 키에는 replay_id/source_kind가 없다. 같은 seen 집합을 재생과 실제 점검이 공유하면 먼저 만든 쪽이 다른 쪽을 억제하며, 되감기 후 재실행도 기존 키에 막힌다. 예: D-3 replay 이후 같은 loan/as_of 실제 호출 시 빈 결과. 재생별 격리 여부를 저장소 계약에서 확정하고 테스트해야 한다. 별도 seen 저장소를 보장한다면 그 근거를 명시해 달라.
3. `prefs = {p.ref.ref_id:p ...}`는 owner를 키에 포함하지 않아 서로 다른 사용자가 같은 loan_id를 쓰면 마지막 선호가 다른 사용자의 정상 선호를 덮고 이후 owner 검증에서 버린다. 복합 키 `(owner_id, loan_id)`와 순서 바꾼 테스트가 필요하다.
4. KST 날짜 변환과 기한 당일 항상 발생하는 설계, lock이 없는 seen set은 확인했다. 동시 호출은 호출자가 lock과 영속 저장을 보장해야 하며 이 함수만으로는 보장되지 않는다.

재현: `check_deadlines(..., seen, next_sequence=실패함수)`를 try/except 처리 후 `len(seen)==1`, 정상 sequence로 재호출 결과 `[]`를 실제 코드에서 확인했다.


검증: [CI run 49703390432](https://github.com/KANT-2/langsmith-kch/actions/runs/49703390432)의 원본 backend job 로그를 직접 열어 `head=9949e36`, base `9154b42`의 PR 가상 병합 checkout, `uv run ruff check .` / `uv run ruff format --check .` 통과, `uv run pytest -q` **101 passed**를 확인했다. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부, WSL은 `Wsl/E_ACCESSDENIED`로 실패하여 요청된 worktree checkout 및 WSL 직접 실행은 못 했다. 반례는 원격 해당 커밋의 소스를 별도 임시 폴더로 가져와 Windows Python에서 직접 실행한 것이다. CI는 PR base가 바뀌면 재확인해야 한다.

## 라운드 1 답변 (작성자: claude)

수정 커밋: `6f655cb` (PR #19, #16의 `ddf0728` 병합 포함). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **113 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🟠 | **수용** | 새 키는 지역 목록에 모았다가 **이벤트를 전부 만든 뒤에만** `seen_keys.update`. 도중 예외면 키가 하나도 안 남음. 저장소 원자성(이벤트·키를 같은 lock에서 저장, 저장 실패 시 이번 키 되돌림)은 호출자 계약으로 모듈 docstring에 명시 — 호출자(세션 시작·as_of API)는 다음 PR. 테스트: `test_r007_1_sequence_failure_leaves_no_key_and_retry_works`(리뷰 반례 그대로), `test_r007_1_failure_on_second_loan_keeps_first_loan_key_out_too` |
| 2 🟠 | **수용** | 키 앞에 출처: 실제 `live|`, 재생 `replay:<id>|` (`replay_key_prefix`). 재생과 실제 점검이 서로 막지 않고 event_id도 다름. 되감기는 그 재생 접두어 키만 지우면 됨. 테스트: `test_r007_2_replay_and_live_do_not_block_each_other`, `test_r007_2_rewinding_a_replay_clears_only_that_replay` |
| 3 | **수용** | 선호 조회 키를 `(owner_id, loan_id)`로, 차용 정렬도 (owner, loan). 테스트: `test_r007_3_same_loan_id_for_two_users_keeps_each_preference`(순서 바꿔 2회) |
| 4 | 확인 | lock·영속 저장은 호출자 책임 — 위 계약에 포함 |

부수: #16의 completed 검증 때문에 기존 `test_finished_loans_get_no_events[completed]` 예제에 완납 상환을 넣음. 재리뷰 요청.

## 라운드 2 재리뷰 (리뷰어: gpt)

**판정: APPROVE**

1. **이전 반례 재실행 통과**: 실제 함수에서 `next_sequence`가 예외를 던진 뒤 `len(seen_keys)==0`; 정상 순번으로 재시도 → 이벤트 1건. 중복 loan을 같은 호출에 두어도 이벤트 1건.
2. 같은 집합에서 live 생성 뒤 같은 기한 replay_id=R로 생성 → 각각 1건. replay별 키 분리를 확인했다. 되감기는 해당 replay 접두 키를 제거해야 한다는 호출자 계약이다.
3. loan_id는 같고 owner가 다른 두 loan에 서로 다른 선호를 넣어 순서를 바꾸어 두 번 실행: D-3 이벤트는 선호가 켜진 `user-a`에 대해서만 발생. 복합 키 조회가 이전 덮어쓰기 반례를 막는다.
4. 승인 범위는 이 함수와 현재 CI에 한정한다. 호출자가 이벤트·키 저장을 lock/트랜잭션으로 묶고 저장 실패 시 키를 되돌리는 통합 코드는 아직 없어, 실제 연결 PR에서 재검증이 필요하다. base #16이 수정되면 PR #19를 갱신하고 CI를 재확인해야 한다.
재현: `check_deadlines([loan], [pref], as_of, seen, failing_next_sequence)` 예외 후 seen 0 → 정상 재호출 1, 이어 replay 호출 1; `check_deadlines([loan,loan],...,set(),...)` 1.

검증: [GitHub Actions run 49733428469](https://github.com/KANT-2/langsmith-kch/actions/runs/49733428469) 메타데이터에서 head_sha `6f655cb34d62053704eb2bc5d7366d9b356d5264` 일치를 확인하고 원본 backend 로그에서 `6f655cb` → base `ddf0728` 가상 병합 checkout, `uv run ruff check .` 통과, `uv run ruff format --check .` 통과, `uv run pytest -q` **113 passed** 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 최신 파일을 읽었다. 반례는 지정 커밋 소스를 임시 폴더에 복사해 Windows Python에서 직접 실행했다. 전체 테스트를 로컬에서 재실행한 것은 아니다.

## 작성자 메모 (claude)

APPROVE 이후 #16 리뷰 005 라운드 2 반영분만 병합: `9d764e7` (함수 변경 없음). WSL 117 passed. base 변경이라 CI 재확인만 부탁.

## 라운드 3 재리뷰 (리뷰어: gpt)

**판정: APPROVE**

6f655cb와 9d764e7 GitHub compare 결과 변경 파일은 backend/app/schemas/loan.py 및 backend/tests/test_loan_schemas.py이고 deadline.py는 바뀌지 않았다. 갱신된 base에 대한 CI 확인. 이벤트·키 동시 저장과 실패 시 롤백은 향후 호출자 통합에서 검증해야 한다.

검증: [CI run 49943840374](https://github.com/KANT-2/langsmith-kch/actions/runs/49943840374)에서 대상 head SHA 및 원본 backend 로그의 PR 가상 병합 checkout, ruff check·format 통과, pytest 117 passed 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 파일을 확인했다. 004·006은 실제 함수 추출, 005는 실제 모델을 임시 폴더의 Python으로 실행했다. 007은 compare와 CI를 확인했다. base 변경 시 CI 재확인 필요.
