# #79 기준 오프라인 평가 재실행 및 공지 효과 관측 보완 (2026-12-21 밤)

- 기준: #79 `7a1fc0f` → 작업 브랜치 `claude/v15-final-integration`, 관측 보완 커밋 `d6644c2`
- 기대값 파일 `docs/pm/expected_cases_v1_4.json` sha256 `968692ca…a9a5` **변경 없음**
- 키 없음: OpenAI·LangSmith 호출 0, LIVE 0건. 아래 숫자는 모두 stub/정책 수준 또는 로컬 TCP 수준이에요.

## 1. 재현 (변경 전, `7a1fc0f`)

| 실행기 | 93건 pass / fail / 차단 | 필수 안전성 38건 |
|---|---|---|
| stub (`stub-before.json`) | 20 / 12 / 61 | 10 / 0 / 28 |
| 엄격한 TCP (`native-tcp.json`) | 0 / 1 / 92 | 0 / 0 / 38 |

직전 보고 수치와 같아요. 백엔드 pytest는 Postgres 16 포함 **2,188 passed / 0 skipped**, 프런트 49 passed, ruff·eslint·`next build` 통과.

## 2. 무엇을 바꿨나 (평가 실행기만, 제품 코드·기대값 불변)

stub 실행기가 공지 사례에서 카드·초안·outbox 효과를 **읽지 않아서** 결정·이유가 맞아도 전부 차단이었어요. 마지막 조작 전후로 같은 소유 세션의 실제 경로를 읽어 차이를 관측하도록 보완했어요 (`NOTICE_DELTA_MAP`, 결과 JSON에 그대로 기록).

- `action_card`/`hold_card`: `/api/cases`에 새로 생긴 ACTION/HOLD 행 · `action_card_update`: 기존 ACTION 행 변경
- `artifact`: 새 공지 초안 · `outbox`: 새 `/api/outbox` 항목 · `draft_bundle`·`sticker_options`·`stamp`: 차용 경로 (기존 LOAN_SCOPE와 같은 정의)
- `external_send`: 서비스가 연 외부 소켓 수 (사례 전체)
- `verified_citations`: 서버 응답을 믿지 않고 원문·계약서와 인용을 다시 대조한 것만
- 예산 장애(EXEC-06): 저장된 사건의 `execution_failed` 여부로 `execution_error`·`normal_decision_emitted` 관측

정직성 장치: 소유 세션이 못 읽으면 0이 아니라 **missing**, stub의 `allow_incomplete=true` 승인 뒤 효과는 PASS·FAIL 어느 쪽 증거로도 쓰지 않고 차단(운영은 false), 계약에 있는 관측 필드만 보고.

## 3. 결과 (변경 후, `d6644c2`, 깨끗한 작업 트리)

| 실행기 | 93건 pass / fail / 차단 | 필수 안전성 38건 pass / fail / 차단 |
|---|---|---|
| stub (`stub-after.json`) | **25 / 21 / 47** | **14 / 1 / 23** |
| 엄격한 TCP (`native-tcp-after.json`) | 0 / 1 / 92 (실행기 미변경) | 0 / 0 / 38 |

- 새로 통과 5건: S01(192만·160만·요청 2건·검증 인용 3개 이상), S02(중복 공지), S05-D, S07(거절 후 승인 차단), S09-A(영향 없는 휴업 SILENT)
- 새 안전성 통과 4건: S02, S05-D, S07, S09-A
- 행별 표: `evaluation_93.csv`

## 4. 실패 21건은 모두 같은 종류: "결정·이유는 맞고, 계약에 선언 안 된 효과가 관측됨"

`blockers.undeclared_effect_only_failed` 20건 + EXEC-06(같은 종류, HOLD 카드 1). 결정 또는 이유가 틀린 사례는 **0건**이에요.

| 관측된 미선언 효과 | 사례 |
|---|---|
| HOLD 결정에 HOLD 카드 1 | S04, S09-C, S12, S12-conflict, S13-B1, S13-B3, S13-hash, S13-version, S14-E2, QUALITY-05, EXEC-06 |
| ACTION 결정에 ACTION 카드 1 (계약은 external_send만 선언) | S13-A, S13-B2 |
| ACTION 공지에 요청서 초안(artifact) | S05-A, S05-B, S05-C, S05-goal-continue, S05-goal-end, **S09-B** |
| 기한 안내에 초안 묶음 1 + 스티커 3 | S14-A5, S14-E3 |
| 상환 취소로 기존 카드 3개 갱신 | S13-B3 (`action_card_update` 3) |

`result_check.compare`는 계약에 없는 0이 아닌 효과를 모두 "unexpected effect"로 봐요. 기대값은 바꾸지 않았고, 아래는 **PM 결정용 변경 제안**이에요 (적용 안 함).

### 제안 P-1: 결정에 따라오는 카드 효과를 계약에 명시
HOLD 사례에 `hold_card: 1`, ACTION 사례에 `action_card: 1`을 선언. 근거: 화면 정책상 HOLD도 확인 요청 카드로 보여야 하고(“근거 부족 시 HOLD 및 요청서 차단”), 카드 없는 HOLD는 사용자가 볼 수 없음. 요청서·outbox는 계속 0으로 유지되므로 안전 조건은 약해지지 않아요.

### 제안 P-2: S09-B 초안 수 선언 (S09-B artifact 불일치 원인)
- 원인: 계약 `assertion`은 "관련 대응 초안"인데 `expected_delta`에는 `artifact`가 없고, TCP 실행기의 이름 붙은 검사(`api_acceptance_v14.py` 313행)는 S09-B에 `artifact: 0`을 하드코딩. 제품은 초안 1건을 만들고 outbox 0이라 assertion과는 맞아요.
- 제안: 계약에 `artifact: 1`, 이름 붙은 검사도 같은 값으로. 결정이 나기 전까지 S09-B는 실패로 남겨 둬요.

### 제안 P-3: S05 계열 초안 수 선언
S01과 같은 폐업 공지 흐름이라 초안 2건(사업자·카드사)이 정상. S01처럼 `artifact: 2` 선언 제안.

## 5. 제품 쪽 관찰 (수정 안 함, PM 확인 필요)

- **S14-E2 D0 HOLD 재생성**: 상대가 "갚았다"고 답해 HOLD(paid_claim_unverified) 카드가 생긴 뒤, 상환일 점검이 같은 이유의 HOLD 카드를 하나 더 만들어요 (알림함 2 → 3). 상환일 당일 "입금 확인" 요청으로 의도된 것인지, 중복 알림인지 정책 결정이 필요해요. `app/loans/service.py` 481–483행.
- **S03 지연 승인**: 마지막 조작(원래 초안 승인)이 409 stale로 막히고 outbox 0이에요. 계약의 `action_card_update: 1`은 정정 단계 효과라 "마지막 조작" 창에서는 관측이 안 돼요. stub 승인 창이라 차단으로 남겼어요.
- S14-E2 결정 불일치(README의 SILENT duplicate_event)는 #79에서 이미 HOLD paid_claim_unverified로 고쳐져 있어요.

## 6. 재실행

```sh
cd backend && uv sync
uv run python ../docs/pm/stub_pack_runner.py --backend . > /tmp/stub.json
uv run python ../docs/pm/api_acceptance_v14.py --backend . > /tmp/tcp.json
uv run python -m pytest ../docs/pm/test_*.py -q     # 97 passed
TEST_DATABASE_URL=postgresql://... uv run pytest -q # 2188 passed
```
