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
