# 약속씨 S17 환불 후속 추적 — 인수인계 (2026-12-17 기준)

이 문서 하나만 읽고 바로 이어서 일할 수 있게 썼습니다. 날짜·커밋·경로는 모두 실제 값입니다.

---

## 0. 한 줄 요약

LangChain 공모전 출품작 **약속씨**(마감 2026-12-21 20:00)에 S17 "환불 후속 추적" 기능을 **팀 합의(12/18 게이트)보다 먼저, 개인 저장소에서만** 만들어 두었다. 백엔드 API · AI 추출기 · 화면이 각각 브랜치로 있고, 화면은 실제 백엔드에 붙여 전 흐름을 확인했다. **팀 저장소에는 아무것도 올리지 않았다.**

---

## 1. 일하는 방식 (사용자 = 김여름, 팀 역할: 데이터·도메인)

### 1-1. 사람과 AI의 역할
- **사용자(여름)**: 방향·범위·우선순위를 정하고, 팀 슬랙 논의를 가져와 판단한다. 최종 승인(팀 PR, 팀 저장소 push, 메시지 발송)은 사용자가 직접 한다.
- **AI(Claude Code)**: 구현·검증·스크린샷·문서까지 끝까지 한다. 화면은 AI가 직접 브라우저로 열어 확인한다(사용자에게 캡처를 부탁하지 않는다). 사용자에게 부탁하는 건 로그인·비밀번호·최종 제출처럼 AI가 할 수 없는 일뿐.
- **답은 한국어로.** 결론 먼저, 표로 대조, 남은 위험은 숨기지 않고 적는다.
- **팀 리뷰는 GPT**: 팀은 PR마다 GPT 리뷰를 받는다(슬랙의 "GPT 승인/재리뷰"). 그래서 이 문서를 GPT에 넘긴다.

### 1-2. 에이전트(세션) 4개 구조
상위 세션 1개가 아래 4개 하위 세션을 띄웠다. 각자 **자기 git worktree + 자기 브랜치**에서 일한다. 서로 파일을 겹쳐 건드리지 않는다.

| 세션 | 브랜치 (origin) | 마지막 커밋 | 맡은 일 |
|---|---|---|---|
| be-refund-api | `claude/be-refund-api-13fdf8` | `151d181` | 환불 서버 API (FastAPI) |
| ai-refund-extract | `claude/ai-refund-extract-0c04c6` | `3885cfa` | 업체 답변에서 날짜·금액 인용 추출 (LangChain) + 평가셋 |
| fe-refund-ui | `claude/fe-refund-ui-e73ff1` | 이 문서가 들어간 커밋 | 환불 화면 (Next.js) |
| biz-launch-plan | `claude/biz-launch-plan-b1f6a0` | `104868d` | 사업 문서(시장·사업 모델·지원서·피치). 제품 코드와 무관 |

- 공통 출발점: 브랜치 `s17-base` (`5312101`, S17 시제품: REFUND 약속 종류 · D+1 수령 확인 · 판정). **팀 main 위가 아님.**
- 워크트리 경로: `C:\dev\yaksokssi\.claude\worktrees\<브랜치 뒷부분>` (예: `fe-refund-ui-e73ff1`, `be-refund-api-13fdf8`)

### 1-3. 규칙 (반드시 지킬 것)
1. **원격 두 개**: `origin` = 개인 저장소 `kyrdufmal-summer/yaksokssi` (push 가능), `team` = 팀 공개 저장소 `KANT-2/langsmith-kch` (**push 금지**, PR도 사용자가 정할 때까지 금지).
2. 커밋은 자기 브랜치에만. 커밋 메시지는 한국어 `feat(ui): …` 형식, 끝에 공저자 줄.
3. 세션마다 고칠 수 있는 폴더가 정해져 있다. 화면 세션은 `frontend/`와 `docs/design/refund-screens/`만, 백엔드 세션은 `backend/`(+`docs/refund-api.md`)만.
4. **세션 사이 소통**: 공유 노트 폴더에 메모를 남기고, 필요한 질문만 세션 메시지로 한 번 보낸다. 계약이 엇갈리면 사용자가 결정한다(12/17 결정: "프론트를 백엔드 계약에 맞춘다").
5. 제품 원칙(문구 포함):
   - 서버가 판정한다(ACTION / SILENT / HOLD). 화면은 판정을 문구로 옮기기만 한다.
   - 실제 발송·결제·송금 UI는 없다. 문의 초안은 "직접 보내 주세요".
   - 금지 문구: 환불 보장, 손해 확정, 자동 발송. 써야 할 문구: "업체가 안내한 날짜", "수령 여부를 확인해 주세요".
   - 예측 · 예정 · 받음을 섞지 않는다. 완료 도장은 서버가 `completed`를 줄 때만.
   - 디자인은 기존 토큰(`sj-` 클래스, tokens.css)과 컴포넌트만 쓴다. 새 색·간격 값 금지.
6. 끝낼 때마다: 테스트 · 린트 · 타입 검사 · 빌드 · 390/1440 스크린샷 → 커밋 → origin push → 보고(스크린샷 경로, 테스트 결과, 바뀐 파일, 브랜치, 남은 위험).

---

## 2. 팀 상황 (슬랙 12/17 오후 합의)

- **팀 저장소 main**: #13 · #14 · #16 · #17 · #19 병합됨. 열린 PR: #15, #18, #20, #21, #22(수아님 화면), #23, #24, #25.
- **v1.5 방향**: S17은 **P1 조건부**, S16(소진 예측)은 로드맵. **12/18 게이트**에서 S17 착수 여부를 정한다. "지금 바로 추가 개발 요청이 아님."
- **우선순위**: **Postgres 영속화를 S17보다 먼저**(영우님 담당). 현재는 앱 전체가 게스트 세션별 메모리 저장이라 재시작하면 사라진다.
- **일정**: 12/18 게이트 → 12/19 18:00 S17 통합 검증 기준 → 12/19–20 유용성 평가(사용자 5명) · 회귀 → 12/20 기능 동결. 기준을 못 맞추면 S17은 로드맵으로 넘긴다.
- **공용 예시 데이터 (S01, 민지)**: 40회 중 8회 사용, 32회 남음 / 결제 240만 원 / 미사용 192만 원 / 남은 할부 원금 160만 원 / **환불 약속 192만 원, 부분 수령 90만 원, 남은 금액 102만 원**.
- **평가**: 기존 93건과 S17 평가는 분모를 나눈다.

### S17 정책 (나경님 정리안) — 현재 구현 대조
| 정책 | 상태 |
|---|---|
| D+1에 한 번 수령 확인 | ✓ `POST /api/refunds/check`, 같은 기한·조건 버전이면 다시 묻지 않음 |
| 알림 기본 켜짐, 등록 때 표시 | ✓ 등록 시트에 체크박스, `reminder_enabled: null`도 켜짐 |
| 증빙 확인된 합계 ≥ 약속 금액이면 완료, 금액을 모르면 HOLD | ✓ `amount_unknown` HOLD |
| 날짜 해석: 명시 날짜, 이번·다음 주 요일, 내일·모레, 답변 시각 기준 한국시간 | ✓ `backend/app/events/refund.py` |
| 미응답은 미수령이 아니고, 다시 묻지 않음 | ✓ |
| S14·S15 회귀 영향 없음 | ✓ `deadline.py` 수정 없음, 기존 테스트 수정 없음, 중복 키 `refund:{id}` + 조건 버전 |
| 정정 시 알림·대기 초안 무효화 | ✓ 버전 올림 + 초안 invalidated. 단 **환불 문의 초안 승인 API가 없어** "승인 시점 재검증"은 아직 해당 없음 |

### 나경님이 여름님께 요청한 4가지 — 남은 구멍
| 요청 | 상태 |
|---|---|
| 완료 뒤 증빙 정정·취소 시 잔액·상태 복원 | ✗ 스키마에 `ReceiptStatus.REVERSED`만 있음. API, 평가 케이스, 화면 없음 |
| 같은 거래를 다른 이미지·형태로 다시 올릴 때 중복 방지 | △ 같은 SHA-256만 잡음. 금액·날짜·거래 기준 규칙 필요 |
| 미사용 금액을 넘는 약속은 오류 대신 사용자 확인 | ✓ HOLD `amount_conflict` → 사용자가 시트에서 확인 |
| 후속 문의에 법적 주장이 들어가면 RAG 검증 | △ 지금 초안은 날짜만 들어간 고정 문구(법적 주장 없음). LLM으로 문구를 만들면 RAG 연결 필요 |

---

## 3. 각 브랜치 상세

### 3-1. 백엔드 `claude/be-refund-api-13fdf8`
- 계약 원본: 그 브랜치의 `docs/refund-api.md`. 코드: `backend/app/refund/{api,service,models,store}.py`, `backend/app/events/refund.py`, `backend/app/schemas/refund.py`
- 경로:
  - `POST /api/session` (쿠키 `kch_session`, 모든 fetch는 `credentials: "include"`)
  - `POST /api/cases/{case_id}/refund-replies` (202, `Outcome`)
  - `POST /api/refunds/check` (`as_of`, 선택 `replay_id`)
  - `GET /api/refunds` (`RefundView[]`), `GET /api/refunds/{id}` (`RefundDetail`)
  - `POST /api/refunds/{id}/confirm` (`RefundView`), `POST /api/refunds/{id}/answer` (`Outcome`), `POST /api/refunds/{id}/receipts` (`Outcome`)
- 변경 요청에는 `Idempotency-Key`. 버전이 낡으면 409 `stale_terms`. 오류 본문은 `{error, message, …}`.
- 팀 세션 격리 브랜치를 합쳐서(`151d181`) 백엔드 + 프론트 + AI 시험 병합 시 충돌 0건, 테스트 417건 통과(세션 보고 기준).
- 실행: `cd backend && uv run uvicorn app.main:app --port 8000`

### 3-2. AI 추출기 `claude/ai-refund-extract-0c04c6`
- `backend/app/agents/refund_extract.py`(인용만 받는 LangChain 추출 + 서버 게이트), `refund_extract_adversary.py`, 평가 `backend/scripts/eval_refund_extract.py`, 데이터 `data/fixtures/refund_replies/{dev,holdout}.json`, 결과 `eval/results/`, 설명 `eval/refund_extract.md`. 평가셋 49건.
- 서버 규칙: `due_quote`와 `amount_quote`는 `reply_text` 안에 그대로 있어야 한다(없으면 422). 금액은 서버가 인용을 다시 읽는다.
- **아직 환불 API에 연결되지 않았다.** 지금은 `refund-replies`에 후보를 직접 넣는다.

### 3-3. 화면 `claude/fe-refund-ui-e73ff1` (이 문서가 있는 브랜치)
- 스택: Next.js 16.5.1(Turbopack, cacheComponents, `params`는 Promise), React 19, Tailwind 4. 테스트는 Node 기본 러너(`npm test`; import에 `.ts` 확장자, `@/` 별칭 없음).
- 핵심 파일:
  - `frontend/lib/refunds.ts`: 서버 타입, `toRefund(view, ctx)`, 단계·문구 규칙
  - `frontend/lib/api.ts`: `refundApi`, 세션, 401 시 읽기만 재시도, `refundErrorMessage`
  - `frontend/lib/refund-fixtures.ts`: 서버와 같은 모양의 연습용 대역
  - `frontend/lib/pass-names.ts`
  - `frontend/components/refund-sheet.tsx`: N6 등록, H9 수령 질문, A13 수령 기록, 조건 반영 시트
  - `frontend/components/refund-screen.tsx`, `frontend/app/refunds/[id]/page.tsx`
  - 홈의 "오늘의 한 가지" 카드: `frontend/app/page.tsx`
  - 요청서 모의 발송 뒤 "환불 진행 확인하기" 링크: `frontend/components/case-screen.tsx`
- 데이터 출처 `NEXT_PUBLIC_REFUND_SOURCE`:
  - `api`: 서버만 쓴다.
  - `fixture`: 연습용 자료만 쓴다.
  - 비워 두면: 서버 연결 실패나 경로 없음(FastAPI 기본 404/405)일 때만 연습용으로 넘어간다.
- 서버가 주지 않는 값: 업체 이름(이용권 API, 없으면 `frontend/fixtures/pass_user_*.json`), 요청서 준비일(사건의 요청서 `created_at`).
- 스크린샷과 상태표: `docs/design/refund-screens/README.md`. `api-01`~`api-19`는 실제 백엔드, `01`~`20`은 연습용 자료, `18-h4d`는 요청서 모의 발송 뒤 연결 화면.
- 검증: 테스트 27건, 린트, `tsc --noEmit`, `next build` 모두 통과. 키보드로 시트 열기·닫기, 초점 가두기, Esc로 원래 버튼에 초점 복귀, 결과 문구로 초점 이동을 확인했다.
- 실제 백엔드로 확인하는 법:
  1. 백엔드 워크트리에서 `CORS_ORIGINS='["http://localhost:3100"]' .venv/Scripts/python.exe -m uvicorn app.main:app --port 8100` 실행
  2. `frontend`에서 `NEXT_PUBLIC_API_URL=http://localhost:8100 NEXT_PUBLIC_REFUND_SOURCE=api npm run build && npx next start -p 3100` 실행
  3. 업체 답변은 `refund-replies`로 넣고, D+1은 `check`에 `as_of: 2026-12-26T09:00:00+09:00`을 주고 돌린다.

---

## 4. 다음에 할 일 (우선순위 순)

1. **12/18 게이트 결과 따르기.** S17이 보류되면 여기서 멈추고, 팀 PR은 올리지 않는다.
2. 착수가 정해지면:
   - (a) 세 브랜치를 팀 main 기준으로 다시 맞춘다(rebase 또는 merge). #22(수아님 화면)와 화면 담당을 조율한다.
   - (b) AI 추출기를 `refund-replies` 앞단에 연결한다.
   - (c) 증빙 정정·취소 API와 완료 상태 복원 + 평가 케이스.
   - (d) 다른 형태로 올린 같은 증빙의 중복 기준.
   - (e) 환불 문의 초안 승인 API + 승인 시점 스냅샷 재검증.
   - (f) 문의 문구가 LLM이 되면 RAG 검증.
3. Postgres가 들어오면 환불 저장소(`backend/app/refund/store.py`)를 같은 인터페이스로 옮긴다.

## 5. 알려진 위험
- `evidence_hash` 형식: 화면은 16진수만 보낸다. 문서 예시에는 `sha256:` 접두사가 보인다 → 합칠 때 확인.
- 쓰기 요청은 401 뒤에 다시 보내지 않는다(새 세션에는 그 약속이 없음). 사용자에게 다시 시도하라고 안내한다.
- 이 백엔드 브랜치만 단독으로 띄우면 이용권·사건 API가 없어서 홈의 "확인할 일"이 오류로 보이고, 요청서 준비일이 "날짜 기록 없음"으로 나온다. 팀 브랜치와 합치면 해결된다.
- 서버 문의 초안에 날짜가 `2026-12-25`처럼 숫자 그대로 들어간다(문구 다듬기 필요, 백엔드 쪽).
