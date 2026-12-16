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
