# 005 기획안 v1.3 신규 스키마 — 개인 선호 · 이벤트 봉투 · 차용

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: feat/tech-loan-schemas / #16 (base: main, #14와 독립)
- 커밋: 9154b42
- 관련 시나리오: S10–S15 (기존 S01–S09 계약 영향 없음)
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
PM의 기획안 v1.3(12/15)이 개인 간 차용과 개인 목표·선호를 추가했고 12/16을 스키마 동결일로 잡음. 11-A · 11-D 설계를 Pydantic으로 옮김.
사용자 결정(12/16): main에서 분기, 가상 예제 fixture 1건씩, 차용용 ProgressStep은 이번엔 안 건드림.

### 바뀐 파일
- `backend/app/schemas/{personal,event,loan}.py` (신규), `__init__.py` (export 8개 추가)
- `backend/tests/test_loan_schemas.py`, `tests/fixtures/{loan_user_a,profile_user_a}.json`
- `docs/schemas/*.schema.json` 8개 추가

### 확인한 것 (명령 + 결과)
WSL: export → ruff check/format → `pytest -q` 81 passed.

### 특히 봐 줄 것
1. 기존 10종 모델·JSON Schema가 한 글자도 안 바뀌었는지
2. 잘못된 상태가 만들어질 수 있는 구멍 (특히 LoanArtifact 확인/발송 분리, Repayment 배분, Preference 알림 3상태)
3. EventEnvelope.sequence를 #14 notice_seq의 일반화로 쓸 때 빠진 필드
4. 시간대 없는 datetime 거부(AwareDatetime)가 기존 모델(naive 허용)과 섞일 때 문제

---

## 리뷰 (리뷰어)
