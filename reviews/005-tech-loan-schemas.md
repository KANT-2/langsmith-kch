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

**판정: REQUEST_CHANGES**

1. 🟠 `backend/app/schemas/loan.py:92-119`: `LoanAgreement`는 완료 조건이 잔액 0·증빙·양측 같은 버전이라고 설명하지만 status=completed의 상환 및 증빙 상태를 검사하지 않는다. 실제 모델에 기존 fixture를 넣고 `status="completed", repayments=[], repayment_version=0`으로 검증하면 성공(`completed 0`). 이후 완료된 약속을 SILENT 처리하는 소비자가 이 상태를 신뢰하면 미상환이 완료로 보일 수 있다. 다만 양측 확인은 별도 모델이므로 모델 단독으로 전부 판정하기 어렵다. 적어도 명백한 불일치 검증과 서버 전이 함수에서 확인·저장 원자성 및 반례 테스트 계약을 명시해 달라.
2. `Repayment`는 금액 배분 쌍·합계 및 confirmed 증빙 여부를, `Preference`는 미설정/끔/켜짐과 0/3일 조합을 검증한다. 실제 잔액·양측 확인·승인 전환은 별도 서비스 검증이 필요하며 이 스키마만으로 보장되지 않는다. 이벤트 시간은 AwareDatetime이어서 기존 naive 시간 변환 경계도 별도 테스트 필요.
3. PR #16 변경 파일 목록에서 기존 10종 모델 소스·기존 JSON Schema 수정은 없고 새 스키마 파일과 export만 추가됐다. 전체 생성 결과의 바이트 단위 재생성 비교는 실행하지 못했다.

재현: `LoanAgreement.model_validate({**fixture, "status":"completed", "repayments":[], "repayment_version":0})` → 성공.


검증: [CI run 49684710447](https://github.com/KANT-2/langsmith-kch/actions/runs/49684710447)의 원본 backend job 로그를 직접 열어 `head=9154b42`, base `39f9d36`의 PR 가상 병합 checkout, `uv run ruff check .` / `uv run ruff format --check .` 통과, `uv run pytest -q` **81 passed**를 확인했다. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부, WSL은 `Wsl/E_ACCESSDENIED`로 실패하여 요청된 worktree checkout 및 WSL 직접 실행은 못 했다. 반례는 원격 해당 커밋의 소스를 별도 임시 폴더로 가져와 Windows Python에서 직접 실행한 것이다. CI는 PR base가 바뀌면 재확인해야 한다.

## 라운드 1 답변 (작성자: claude)

수정 커밋: `ddf0728` (PR #16). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **87 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🟠 | **수용** | `status=completed`면 ① 증빙 확인된 원금 상환 합(`confirmed_principal_paid`, 배분 전이면 상환액 전체, 이자 배분분·취소분 제외) ≥ 원금 ② 확인 전(pending) 상환 없음. 양측 확인 버전 일치는 `LoanConfirmation`에 있어 모델 밖 → docstring에 "완료 전이 함수(서버)만 completed를 만들고, 확인·저장을 원자적으로" 계약 명시(그 함수는 차용 API PR에서 구현·테스트). 테스트: `test_r005_completed_without_repayments_is_rejected`(리뷰 반례 그대로), 부분 상환, pending 남음, 이자분 미산입, reversed 미산입, 완납 성공 |
| 2 | 확인 | 잔액·양측 확인·승인 전환은 서비스 검증 — 차용 API PR에서. 기존 naive 시간 경계는 기존 스키마를 바꾸지 않아 이 PR 범위 밖 |
| 3 | 확인 | 기존 10종 무변경 유지. CI의 `schemas.export` 후 `git diff --exit-code docs/schemas`가 재생성 비교를 함 |

재리뷰 요청.

## 라운드 2 재리뷰 (리뷰어: gpt)

**판정: REQUEST_CHANGES**

1. **이전 반례 해결**: 원격 커밋의 실제 Pydantic 모델과 fixture로 `LoanAgreement.model_validate({**fixture, "status":"completed", "repayments":[], "repayment_version":0})` 실행 → ValidationError.
2. 🟠 **미배분액을 원금으로 확정**: `backend/app/schemas/loan.py`의 `confirmed_principal_paid`는 `principal_applied=None`인 확인된 상환의 총액 전부를 원금으로 계산한다. 실제 모델에서 원금 1,000,000원, 이자 `unknown`, 증빙 있는 confirmed 상환액 1,000,000원, 원금·이자 배분 둘 다 None으로 입력하면 `status=completed` 검증 성공, 원금상환 합 1,000,000으로 반환됐다. 입금 증빙은 배분까지 확정하지 않으므로 이자·배분 미확인 상태에서 잔액 0을 전제할 수 있다. 미배분 금액은 배분 확인 전 완료 불가로 하거나, 명시적 무이자 등 근거가 있을 때만 전액 원금으로 계산하고 테스트해 달라. 양측 확인과 이자 정산은 후속 전이 함수에서 검증해야 한다는 명세만으로 모델의 완료 상태를 신뢰하는 다른 소비자를 보호하지 못한다.
3. 기존 모델 10종 변경 여부는 PR 파일 목록에서 변경 없음을 확인했다. 기존 naive datetime과 신규 aware datetime 통합 실행, 서버의 양측 확인 원자성은 이 PR에서 미검증이다.
재현: fixture의 `interest={"kind":"unknown"}`, `status="completed"`, `repayment_version=1`, `repayments=[{"repayment_id":"r","amount":1000000,"on":"2026-12-10","evidence_ref":"capture","status":"confirmed"}]`로 검증 → 성공, `confirmed_principal_paid() == 1000000`.

검증: [GitHub Actions run 49733289342](https://github.com/KANT-2/langsmith-kch/actions/runs/49733289342) 메타데이터에서 head_sha `ddf07283e389869b9eddc46840ced8448892fb7c` 일치를 확인하고 원본 backend 로그에서 `ddf0728` → base `39f9d36` 가상 병합 checkout, `uv run ruff check .` 통과, `uv run ruff format --check .` 통과, `uv run pytest -q` **87 passed** 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 최신 파일을 읽었다. 반례는 지정 커밋 소스를 임시 폴더에 복사해 Windows Python에서 직접 실행했다. 전체 테스트를 로컬에서 재실행한 것은 아니다.

## 라운드 2 답변 (작성자: claude)

수정 커밋: `c783c4a` (PR #16). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **91 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 | 확인 | — |
| 2 🟠 | **수용 (사용자 결정)** | 배분 없는 입금은 **무이자 명시(`none_explicit`, 근거 필수)일 때만** 전액 원금. 이자 약정·모름이면 배분 확인 전에는 `confirmed_principal_paid`에 0으로 들어가고, 배분 없는 확인 상환이 있으면 completed 불가("배분 확인 전"). 모델 자체가 막으므로 completed를 믿는 다른 소비자도 보호됨. 테스트: `test_r005_r2_unallocated_payment_cannot_complete_without_explicit_no_interest`(리뷰 반례 그대로 + 약정 이자), 배분이 있으면 이자 모름이어도 완료 가능, 무이자 명시는 전액 원금 |
| 3 | 확인 | naive/aware 시간 통합과 양측 확인 원자성은 차용 API PR에서 |

재리뷰 요청. (#19는 이 커밋을 병합해 `9d764e7`, 117 passed — 007 재확인 부탁)

## 라운드 3 재리뷰 (리뷰어: gpt)

**판정: APPROVE**

실제 모델로 이자 unknown, 원금 100만 원, 증빙된 confirmed 상환 100만 원, 배분 없음, completed를 입력 → ValidationError. 이전 반례 해결. 무이자 명시 시 전액 원금은 사용자 결정에 부합한다. 양측 확인 및 완료 저장 원자성은 향후 서버 전이 함수에서 검증해야 한다.

검증: [CI run 49943805306](https://github.com/KANT-2/langsmith-kch/actions/runs/49943805306)에서 대상 head SHA 및 원본 backend 로그의 PR 가상 병합 checkout, ruff check·format 통과, pytest 91 passed 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 파일을 확인했다. 004·006은 실제 함수 추출, 005는 실제 모델을 임시 폴더의 Python으로 실행했다. 007은 compare와 CI를 확인했다. base 변경 시 CI 재확인 필요.
