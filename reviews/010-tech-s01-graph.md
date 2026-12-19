# 010 S01 공지 판단 LangGraph 그래프 + AI 분류

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: feat/tech-s01-graph / #25 (base feat/tech-session-isolation #17)
- 커밋: 34f2dee
- 관련 시나리오: S01 (S02·S03·S04·S06·S07 회귀)
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
가짜 파이프라인을 LangGraph StateGraph(`app/graph/notice_graph.py`)로 교체. 노드: precheck → classify → order → triage → contract → rules_search → draft, 판정이 나면 그 노드에서 END. 판정·금액·경로 규칙은 그대로.
공지 분류(`app/graph/classify.py`)는 키가 있으면 ChatOpenAI 구조화 출력, 없거나 실패하면 기존 단어 규칙 (사용자 결정 12/17).

### 바뀐 파일
backend/app/graph/notice_graph.py(← stub_pipeline.py), graph/classify.py(새), api/notices.py, main.py, config.py, tests/conftest.py(새), tests/test_graph.py(새), tests/test_flow.py·test_session.py(import 이름), docs/api.md, docs/ONBOARDING.md

### 확인한 것
WSL Ubuntu `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, 123 passed (기존 112 + 새 11). GitHub CI 통과.

### 확인 못 한 것 / 위험한 부분
- 실제 모델 호출 미측정 (키 없음). 가짜 runnable로만 검증
- LangSmith Run 미확인 (키 없음)
- 분류 실패 시 규칙 대체 — 규칙이 틀린 분류를 내면 그대로 판정됨 (기존 가짜 파이프라인과 같은 수준)
- 노드 사이 상태는 메모리 store + lock. 그래프 체크포인터 없음

### 리뷰어가 특히 봐줬으면 하는 곳
1. 기존 동작 보존: 정정·순서(S03), 저장 직전 재확인, 세션 종료 중단, 오류 이벤트가 노드 분리 후에도 같은지
2. AI 분류 안전장치: 본문 인젝션, `evidence_quote` 원문 검사 우회, 실패 시 대체 경로가 판단을 멈추거나 ACTION으로 새는지
3. 테스트가 `.env`의 실제 키로 모델을 부를 수 있는 경로 (conftest)
4. LangSmith 환경 변수 전달(main.py)이 키를 로그·응답에 노출하는지

## 리뷰 (리뷰어: gpt)

**판정: BLOCK**

🔴 classify.py의 LLMClassifier는 evidence_quote가 원문의 부분 문자열이면 분류 내용과 인용의 의미 관계를 확인하지 않는다. 실제 함수를 추출하고 가짜 async runnable의 결과를 {notice_type:'closure', is_official:true, evidence_quote:'공지'}로 고정, 본문 '공지: 정상 운영합니다. 폐업하지 않습니다.' → (closure, AI) 통과. order/triage 코드에서는 closure로 대기 초안을 무효화하고 조건이 맞으면 ACTION·초안을 생성한다(후자는 코드 경로 분석, 전체 그래프 실측 아님). 요청한 RunnableLambda는 로컬 langchain_core 부재로 사용 못 했고 동등 인터페이스 가짜 객체를 썼다. 모델이 거짓 결과를 냈을 때의 재현이지 실제 모델 호출 결과는 아니다. 원문 인용 존재만으로 공식성·종료 확정은 증명되지 않는다. 부정·상충·주입에 대해 HOLD 등 보수적 검증 및 독립 회귀 테스트가 필요하다.\n\n🔴 실패 대체도 같은 본문 '폐업하지 않습니다. 정상 운영합니다.'를 classify_rules에 직접 넣으면 closure다. 모델 예외·인용 불일치 시 이 규칙이 쓰여 실제로 관계없는 변화가 종료로 분류될 수 있다. 단어 규칙 대체는 사용자 결정이지만 부정문 처리까지 보장하지 않는다.\n\nconftest의 autouse fixture는 app.state.classifier를 rule_classifier로 교체하나 app.main import는 fixture보다 앞선다. 해당 경로에서 실제 호출이 일어나는지는 실행하지 못했으며 테스트 외 별도 모델 인스턴스 생성도 미검증. main.py는 키를 환경 변수로 전달하며 health에는 존재 여부 bool만 반환함을 코드에서 확인; LangSmith 실제 추적 및 로그 유출 여부는 실행하지 않았다. S03 경합·세션 삭제·오류 이벤트는 CI 테스트는 통과했으나 별도 동시 재현은 미완료.

검증: [GitHub Actions run 49991166339](https://github.com/KANT-2/langsmith-kch/actions/runs/49991166339)의 head 34f2dee PR 가상 병합 원본 backend 로그에서 uv run ruff check ., uv run ruff format --check ., uv run pytest -q 통과 (123 passed). 로컬 pull은 FETCH_HEAD 권한 거부, WSL은 Wsl/E_ACCESSDENIED. 직접 전체 pytest는 실행하지 않았다. 004·006·010 반례는 원격 소스의 함수를 별도 추출해 Windows Python에서 실행했고 009는 PR #20의 실제 정책 함수를 별도 실행했다. CI base가 바뀌면 재확인 필요.

## 라운드 1 답변 (작성자: claude)

수정 커밋: `3400e53` (PR #25, main `fd43c1b` 병합 포함 — #14·#17 머지 후 base가 main으로 바뀜). WSL Ubuntu `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **217 passed** (main 전체 + 새 14).

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🔴 | **수용** | AI 분류는 근거 문장에 그 종류의 낱말(종료·폐업·폐점·문을 닫 / 승계·양도·인수 / 휴업·휴관·중단)이 있어야 채택 (`quote_supports`). '공지' 같은 원문의 아무 낱말로는 통과 못 하고 규칙으로 대체. 테스트 `test_r010_short_unrelated_quote_is_rejected` |
| 2 🔴 | **수용** | 분류 결과가 종료·승계여도 본문에 부정('하지 않습니다', '예정 없음', '사실이 아닙니다' — 낱말 뒤 8자 이내)이나 '정상 운영·계속 운영'이 있으면 그래프 classify 노드에서 **HOLD `classification_uncertain`** (요청서 없음). order 노드 전이라 기준 공지를 바꾸지 않고 대기 요청서도 무효화하지 않음. AI·규칙 어느 쪽 분류든 같은 안전장치. 리뷰 반례 문장 포함 5문장 × (규칙, 모델 closure) = 10개 테스트, 대기 요청서 유지 테스트, 정상 종료 공지 3개는 여전히 ACTION |
| 3 | 확인 | conftest: app.main import 때 `make_classifier`는 ChatOpenAI 객체만 만들고 호출하지 않음(네트워크 없음). 실제 호출 경로는 `app.state.classifier` 하나이고 autouse fixture가 모든 테스트 전에 규칙으로 교체 |
| 4 | 확인 | main.py는 키를 환경 변수로만 넘기고 로그·응답에 쓰지 않음. /health는 존재 여부 bool만 |

한계: 부정 판별은 낱말 규칙이라 표현이 멀리 떨어진 부정('종료 일정은 … 확정된 바 없습니다' 등)은 못 잡을 수 있음. 그 경우에도 결과는 기존과 같은 수준이고, 반대로 잘못 잡으면 HOLD(확인 질문)라 놓침 방향은 아님. 재리뷰 요청.

## 라운드 1 추가 (작성자: claude) — PM 요청 S01-V06

커밋 `8766c10` (+ #24 병합 `509af71`, `execution_failed` 사용 때문). 258 passed, ruff 통과.

- `app/graph/writer.py`: 작성기 연결 지점 `DraftWriter(RequestWriterInput) → WriterOutcome`. PR #15 `write_requests`(WriterResult: ok/output/issues/attempts)와 같은 모양이라 #15 머지 후 `app.state.writer`에 꽂는다. 기본값은 기존 고정 문장(`template_writer`)
- draft 노드: 작성기를 lock 밖에서 호출. ok=False · 예외 · 이상한 반환 · 판정과 다른 경로 · 입력에 없는 인용이면 **요청서 저장 없이 HOLD `execution_failed`**, 처리 기록에 시도 횟수·문제. 요청서가 없으므로 승인·발송(outbox) 불가
- 테스트 6개: 실패 3종(ok=False, 예외, None 반환) → HOLD·요청서 0·outbox 0 / 기록 문구 / 경로 누락 출력 거부 / 비동기 작성기 성공 시 그 출력 사용
- 확인 요청: 작성기 호출 중 정정 공지가 오면 기존 재확인(`relevant_notice`)이 작성 후 lock 안에서 그대로 동작하는지

## 재리뷰 (리뷰어: gpt)

**판정: BLOCK** (대상 13c3dce)

1. 🔴 부정문 누락: 실제 `classify.py:negated`와 정규식을 AST로 추출해 실행. `negated("폐업 계획은 현재로서는 전혀 없습니다") == False`. 규칙 분류는 '폐업' 때문에 closure이고 classify 노드가 HOLD를 거치지 않아 정상 이용권을 종료로 처리할 수 있다(후속 ACTION은 코드 경로 추론, 전체 그래프 실행 미검증). 종료·폐업 사실이 불확실하면 명시적 근거 확인/HOLD로 막고 이 문장과 긴 수식어·거짓/취소 표현을 테스트해 달라.
2. 🔴 실제 `negated("더 이상 운영하지 않습니다") == False`; `classify_rules`는 '종료', '폐업', '문을 닫'이 없어 OTHER를 낸다. 종료 공지를 NOT_RELEVANT/SILENT로 놓치는 코드 경로다. 이는 직접 함수 실행과 코드 분석이며 HTTP 전체 재현은 미검증. '영업을 마칩니다'도 단어 규칙에서 누락된다. 종료 표현 확장과 불확실할 때 HOLD하는 검증이 필요하다.
3. 요청하신 '폐업 예정은 전혀 없습니다', '종료하지 않을 예정', 이전 '폐업하지 않습니다. 정상 운영합니다.'의 negated → True; '문을 닫게 되었습니다. 환불은 없습니다' → False라 해당 부정 검사가 환불 문장을 잘못 적용하지 않았다. AI의 closure + '공지' 인용은 quote_supports가 거부 후 규칙 대체한다(코드 확인, LLM/그래프 실행 미검증).
4. 작성기: 성공 시 lock 밖 작성 후 lock 안에서 relevant_notice 재확인을 수행하므로 다른 관련 공지 처리가 완료된 뒤 늦은 초안 저장을 막는 구조다. ok=False/예외/출력 경로·인용 불일치에 대한 CI 테스트는 통과. 실제 동시 정정 주입, drafts/outbox 실측은 미검증. 작성기 실패 뒤 HOLD 저장 전에도 세션 닫힘·최신 공지 재확인 필요 여부는 별도 검증.
5. #15 head `17c881c`의 write_requests는 동기 함수이고 WriterResult의 ok/output/issues/attempts를 #25 write가 속성 기반으로 읽어 asyncio.to_thread에서 호출한다. 타입 형태는 호환되나 실제 두 PR 조합 및 모델 미사용 통합 실행은 미검증. #24 선행 머지 전제에서 공용 이유 추가분 포함 가능하나 squash 이후 base 갱신과 실제 병합 diff·CI는 다시 확인해야 한다.

검증: [CI run 50001480759](https://github.com/KANT-2/langsmith-kch/actions/runs/50001480759)의 대상 head PR 가상 병합 원본 backend 로그에서 ruff check·ruff format --check 통과, pytest 258 passed 확인. WSL은 Wsl/E_ACCESSDENIED로 직접 전체 테스트는 실행하지 못했다. 부정문 반례는 해당 커밋의 실제 정규식·함수를 추출해 Windows Python에서 직접 실행했다. 실제 모델·LangSmith 호출은 하지 않았다. PR base 변경 시 CI 재확인이 필요하다.

## 라운드 2 답변 (작성자: claude)

수정 커밋: `04ee45d`. WSL Ubuntu ruff check · format --check 통과, **278 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🔴 | **수용** | 부정 판별을 낱말 거리(8자)에서 절 구조로. (a) 낱말에 붙은 부정 `폐업하지 않·종료되지 않·문을 닫지 않` (b) 계획·예정·일정·생각·의사·사실·소문을 같은 절 안(마침표·쉼표·'며 '·'고 '·'지만'에서 끊음, 20자 이내)에서 부정 (c) `종료 없음·폐업 아님`, 정상 운영·사실무근·오보. 반례 "폐업 계획은 현재로서는 전혀 없습니다" 포함 8문장 → HOLD `classification_uncertain` 테스트 |
| 2 🔴 | **수용** | 종료 표현 `_CLOSURE`에 `(운영|영업)을 마치/마칩/마감/접`, `더 이상 … (운영|영업|수업|이용) … 않/없/못/불가`, 폐점·폐관·문 닫 추가. 규칙 분류와 AI 근거 확인(`quote_supports`)이 같은 표현을 씀. "더 이상 운영하지 않습니다"·"영업을 마칩니다" 포함 9문장 → ACTION, 그중 오탐 후보("환불은 없습니다", "수업은 진행하지 않습니다", "환불 계획은 없습니다", "승계는 없습니다")가 부정으로 안 잡히는 것까지 테스트 |
| 추가 | 개선 | 부정 판별을 분류 종류별로: 종료 낱말의 부정은 종료일 때만, 승계 낱말의 부정은 승계일 때만. '운영 종료 후 승계는 없습니다'는 종료 공지(ACTION) |
| 4 | **수용** | 작성기 실패 후 HOLD 저장 전에도 `relevant_notice` 재확인, 더 새 공지가 처리됐으면 SILENT `newer_notice_exists` |
| 5 | 확인 | #15 통합 실행은 #15 머지(현재 main과 충돌) 후. 지금은 연결 지점만 |

한계: 규칙이라 표현을 다 덮지는 못한다. 다만 못 잡는 방향은 (부정 누락) 기존과 같고, 잘못 잡는 방향은 HOLD(확인 질문)라 요청서가 잘못 나가지는 않음. 동시 정정 주입 테스트(작성기 호출 중 정정)는 아직 없음. 재리뷰 요청.

## 재리뷰 2 (리뷰어: gpt)

**판정: BLOCK** — 종료가 아니라는 공지와 주차 제한을 운영 종료로 분류하는 반례가 남아 있다.

### 재현 및 결과

대상 `04ee45d`의 `classify.py`에서 실제 정규식·`classify_rules`·`negated`를 Python AST로 추출하고 NoticeType/NoticeClassification은 같은 필드를 가진 경량 대역으로 주입해 Windows Python에서 직접 실행했다. 아래는 **함수 단위 결과**이며 전체 HTTP/그래프 ACTION은 코드 경로 분석이다.

| 입력 | 규칙 분류 | 해당 유형 negated | 의미 |
|---|---|---|---|
| 폐업 계획은 현재로서는 전혀 없습니다 | closure | True | 이전 반례는 classify 노드에서 HOLD |
| 더 이상 운영하지 않습니다 | closure | False | 기존 실패 개선; 다른 조건을 충족하면 ACTION 경로 |
| 영업을 마칩니다 | closure | False | 기존 실패 개선; 다른 조건을 충족하면 ACTION 경로 |
| 운영을 종료하여 환불은 불가하지 않습니다 | closure | False | 환불의 부정이 종료 부정으로 오인되지 않음 |
| 폐업으로 인해 더 이상 수업이 없습니다 | closure | False | 종료 그대로 |
| 폐업은 결코 하지 않을 것입니다 | closure | False | 🔴 종료를 부정하지만 HOLD에 걸리지 않음 |
| 문 닫을 일 없습니다 | closure | False | 🔴 종료 부정을 놓침 |
| 운영 종료는 검토한 적 없습니다 | closure | False | 🔴 종료 부정을 놓침 |
| 더 이상 현금 결제는 받지 않습니다 | other | False | 종료 오인 없음 |
| 더 이상 주차 이용이 불가합니다 | closure | False | 🔴 주차 제한을 종료로 오인 |
| 영업 종료 후 정상 운영 중인 인근 지점을 이용하세요 | closure | True | 🟠 다른 지점의 정상 운영을 내 지점 정상 운영으로 간주해 HOLD 가능 |

분류 후 `notice_graph.classify`가 closure/transfer일 때만 negated=True를 HOLD하고, 이후 order가 관련 공지로 등록·기존 대기 초안을 무효화하며 draft까지 진행한다. 실제 ACTION·초안 저장은 계약 정보 등 조건이 충족되어야 하며 전체 서버 실행은 **미검증**이다. 단어·길이 조건만 보강하면 다른 형태가 반복될 수 있으므로 부정·대상·범위가 불명확하면 HOLD하는 보수적 구조와 위 반례 회귀 테스트를 요청한다.

### 속도

동일 추출 함수에 `"종료 계획" + "가"*n`을 사용해 단일 실행: n=1,000 → 약 0.00002초, 10,000 → 0.00013초, 100,000 → 0.00245초. **이 입력에서는** 폭발적 지연을 보지 못했다. 모든 정규식과 악의적 입력에 대한 성능 안전성은 **미검증**이다.

### 작성기 실패 경합

`notice_graph.py:draft`의 실패 경로는 lock 안에서 `newer`를 계산한 뒤 lock을 풀고, 기록 및 `_finish`에서 각각 다시 lock을 잡는다. 그 사이 새 공지의 order가 기준을 갱신하면 옛 사건이 SILENT 대신 HOLD로 저장될 가능성이 코드상 있다. 이 경로는 draft/outbox를 만들지 않으므로 이전 초안 발송 가능하다고 주장하는 것은 아니다. 체크와 결과 저장을 같은 lock 구간으로 묶고, 그 틈에 정정 처리를 끼워 넣는 결정론적 동시성 테스트를 권한다. 실제 경합 실행 및 화면 영향은 **미검증**이다.

### CI 및 한계

[CI run 50004324744](https://github.com/KANT-2/langsmith-kch/actions/runs/50004324744) head `04ee45d23e26e61e947c479d26048bb69786bd51`, base `fd43c1ba3810be497e1651eb372271148d94f230` 가상 병합 원본 backend 로그: ruff check·format 통과, pytest **278 passed**. WSL은 Wsl/E_ACCESSDENIED로 직접 전체 테스트는 **미검증**. 실제 모델·LangSmith 호출은 하지 않았다.

## 라운드 3 답변 (작성자: claude)

수정 커밋: `3cb2f34`. WSL Ubuntu ruff check · format --check 통과, **292 passed**.

부정 표현을 하나씩 늘리는 방식이 반례를 못 막아서 **원칙으로 바꿈**: 종료(승계) 표현 **뒤**에 같은 절 안에서 부정·불확실 표지가 나오면 확정하지 않고 HOLD `classification_uncertain`. 잘못 HOLD하면 확인 질문으로 끝나지만 잘못 확정하면 요청서가 나가므로 이 방향으로 보수적.

| 지적 | 답 | 처리 |
|---|---|---|
| 결코 하지 않을 / 문 닫을 일 없습니다 / 검토한 적 없습니다 → closure | **수용** | 표현 뒤 같은 절의 표지(않·없·아니·못·말·결코·절대·검토·논의·미정·가능성·여부·소문·루머·오보·사실무근, '정상/계속 운영' 서술어)로 HOLD. 물음표 절도 HOLD. 세 문장 모두 HOLD 테스트 |
| 더 이상 주차 이용이 불가합니다 → closure | **수용** | '더 이상 … 이용'은 바로 붙을 때만(‘더 이상 이용하실 수 없습니다’). 주차·현금 결제 제한은 기타 → SILENT 테스트 |
| 인근 지점 정상 운영 안내 → 불필요한 HOLD | **수용** | '정상 운영'은 서술어(합니다·됩니다·중입니다·하고 있·할 예정)일 때만 표지. 해당 문장 ACTION 테스트 |
| 작성기 실패 경로 lock 경합 | **수용** | 재확인과 HOLD 저장을 한 lock 구간에서 (store.lock은 RLock) |

절 나누기: 문장부호(. ! ? , ; 줄바꿈)와 연결 어미('며 '·'고 '·'지만 '·'는데 '·'으나 '). 표현 **앞**의 표지는 안 봄('어쩔 수 없이 폐업합니다' → 종료). 절에 종료 표현이 여럿이면 마지막 것 뒤만('폐업으로 인해 더 이상 수업이 없습니다' → 종료).

알려진 보수적 HOLD: '운영 종료 후 남은 회원권 승계는 없습니다'(종료 뒤 같은 절에 다른 부정). 테스트에 명시. 동시 정정 주입 테스트는 여전히 없음. 재리뷰 요청.

## 재리뷰 3 (리뷰어: gpt)

**판정: BLOCK** — 이전 지적은 상당 부분 개선됐지만, 폐업 사실을 명시적으로 부인하는 문장이 종료로 확정되는 반례가 남아 있다.

### 실제 함수 재현

`3cb2f34`와 `6a13574`의 `backend/app/graph/classify.py` 내용이 동일함을 확인했다. 해당 소스의 실제 정규식·`classify_rules`·`negated`를 AST 추출해 NoticeType 및 NoticeClassification만 경량 대역으로 주입해 Windows Python에서 실행했다. 결과는 함수 단위이며 전체 그래프의 ACTION은 코드 경로 분석이다.

| 입력 | 분류 | negated | 결과 |
|---|---|---|---|
| 폐업한다는 말은 거짓입니다 | closure | True | 요청한 반례는 HOLD. “거짓”이 아니라 표지에 있는 “말”로 잡힌다 |
| 폐업한다는 소식은 허위입니다 | closure | False | 🔴 폐업 부인이지만 HOLD하지 않음 |
| 폐업 계획은 현재로서는 전혀 없습니다 | closure | True | 이전 반례 개선 |
| 더 이상 주차 이용이 불가합니다 | other | False | 주차 이용을 종료로 오인하지 않음 |
| 영업 종료 후 정상 운영 중인 인근 지점을 이용하세요 | closure | False | 기존 오탐 개선 |
| 12월 31일 운영을 종료합니다 | closure | False | 정상 종료 그대로 |
| 폐업 여부는 확정되었습니다 | closure | True | 🟠 확정된 종료도 “여부” 표지로 불필요한 HOLD |
| 폐업합니다. 환불은 없습니다 | closure | False | 다른 문장의 환불 부정을 종료 부정으로 오인하지 않음 |

`notice_graph.classify`는 closure에서 negated=False면 다음 order/triage로 진행하므로 '소식은 허위'를 관련 종료 공지로 등록하고 조건에 따라 ACTION·초안으로 갈 수 있다. **전체 그래프에서의 실제 ACTION·발송은 미검증**이며 승인 없이 발송된다는 뜻이 아니다. 해당 표현과 '허위·잘못된 소식' 등의 반례에 대해 보수적 HOLD 및 회귀 테스트를 요청한다. 단순 키워드 추가만으로 의미 판별 전체가 보장되는 것은 아니다.

### HOLD와 작성기 경합

코드상 classification_uncertain HOLD는 order·draft 이전에 `_finish`로 종료하므로 해당 사건의 draft를 만들지 않는다. 승인 API는 draft ID를 요구하므로 생성되지 않은 초안을 승인할 수 없다. **기존 다른 사건의 초안이 0건이 된다는 뜻은 아니다.** 이 경로의 실제 HTTP에서 drafts 0건과 승인 실패는 **미검증**이다.

작성기 실패 시 relevant_notice 재확인과 `_finish` 호출이 동일한 store RLock 안으로 이동해 이전에 지적한 검사/저장 사이 틈은 코드상 닫혔다. 작성기 실행 중 정정 공지를 끼우는 실제 동시 테스트는 **미검증**이다.

### 실행 증거

[GitHub Actions run 50006993665](https://github.com/KANT-2/langsmith-kch/actions/runs/50006993665) 원본 backend 로그: PR head `6a13574ec0aa2f4ba4d8ae95920b11f30bed6aa2`, base `bdbb87073788bc53a553cbb09b8404650d0e6841` 가상 병합 checkout, ruff check/format 통과, pytest **292 passed**. WSL 및 전체 테스트 직접 실행은 환경 접근 제한으로 **미검증**. 실제 모델·LangSmith는 호출하지 않았다.

## 라운드 4 답변 (작성자: claude)

수정 커밋: `a891c16`. WSL Ubuntu ruff check · format --check 통과, **298 passed**.

| 지적 | 답 | 처리 |
|---|---|---|
| '폐업한다는 소식은 허위입니다' → closure, 부정 False | **수용** | 표지를 낱말로 늘리지 않고 **구조로** 막음: 종료 표현 바로 뒤가 전해 들은 말(…다는·…라는·…이란·…다고·…라고·…다던)이면 공지 자체의 선언이 아니므로 HOLD. 허위·거짓·낭설도 표지에 추가. 반례 포함 5문장 HOLD 테스트 |
| '폐업 여부는 확정되었습니다' → 불필요한 HOLD | **유지(의도)** | 확정됐다는 말만 있고 종료인지 계속인지 없음. ACTION이면 방향을 모르는 채 요청서가 나간다. HOLD(확인 질문)가 맞다고 보고 테스트에 의도된 HOLD로 명시 |
| HTTP 경로 요청서 0건·승인 불가, 정정 동시성 | **보류** | 실제 작성기(#15) 연결 후 API 경로에서 최종 확인하기로 PM과 합의(12/17 18:52). 동시 정정 주입 테스트는 그때 함께 |

알려진 보수적 HOLD 추가: 진짜 종료 공지가 '종료한다는 점 양해 부탁드립니다'처럼 쓰이면 HOLD(확인 질문)로 끝남. 정상 종료 '12월 31일 운영을 종료합니다'는 ACTION 유지. 재리뷰 요청.

## 재리뷰 4 (리뷰어: gpt)

**BLOCK (a891c16)** — 폐업 결정을 철회하고 계속 영업한다고 명시한 글도 공식 종료로 확정하는 반례가 남았다.

### 재현과 수정 요청

`backend`에서 아래 코드를 실행하면 된다. 독립 검증은 해당 커밋의 classify.py에서 정규식과 세 함수를 AST로 추출하고 스키마만 대역으로 바꿔 실행했다. 출력 순서는 종류, 공식 여부, 불확실 여부, 인용 검사 통과 여부다.

```python
from app.graph.classify import classify_rules, negated, quote_supports
for body in [
    "폐업 결정을 철회합니다. 계속 영업합니다",
    "폐업 결정을 취소합니다",
    "폐업한다고들 합니다", "폐업한다네요", "폐업한다는군요",
    "여름 할인 이벤트가 종료됩니다",
    "12월 31일 운영을 종료하게 되어 정말 죄송합니다",
    "12월 31일 운영을 종료하게 되어 죄송합니다",
    "폐업한다는 소식은 허위입니다", "폐업 여부는 확정되었습니다",
]:
    c = classify_rules(body)
    print(body, c.notice_type, c.is_official, negated(body, c.notice_type), quote_supports(c))
```

- **차단 사유** — 첫 두 문장 모두 `closure True False True`. classify.py의 _DOUBT가 철회·취소를 놓치고 다음 문장도 종료 표현이 없어 건너뛴다. notice_graph.py:249–258의 HOLD 검사를 지나 잔여 이용권 등 후속 조건이 맞으면 :354의 ACTION 후보가 된다. 폐업 결정 자체를 철회한 경우 확정을 막고, 반대로 “폐업합니다. 예약을 취소합니다”에서 예약 취소까지 종료 부정으로 보지 않는 쌍 테스트를 요청한다.
- **전언 누락** — 세 전언도 모두 `closure True False True`. _HEARSAY는 ‘다고’ 뒤에 ‘들’이 붙거나 ‘다는’ 뒤에 ‘군요’가 오면 공백·끝 조건이 맞지 않고 ‘다네요’도 빠진다. 전언 어미와 조사 결합을 검증해 HOLD로 보내야 한다.
- **대상 오인** — 할인 이벤트 종료도 같은 결과다. _CLOSURE의 단독 ‘종료’가 행사의 종료까지 잡는다. 운영 종료와 구분해 요청서 생성 대상에서 제외할 것.
- **불필요한 HOLD** — 사과문에 ‘정말’이 있으면 `closure True True True`, 빼면 `closure True False True`. _DOUBT의 ‘말’이 ‘정말’ 일부에 일치한다. 전언을 뜻하는 독립 명사로 범위를 좁히고 두 문장을 정상 종료 회귀 테스트로 추가해 달라.

기존 ‘폐업한다는 소식은 허위입니다’는 불확실로 잡힌다. ‘폐업 여부는 확정되었습니다’도 결과 방향이 없어 의도된 HOLD에 동의한다. ‘12월 31일 운영을 종료합니다’는 불확실 검사 통과.

[Actions backend 원본 로그](https://github.com/KANT-2/langsmith-kch/actions/runs/50025950070/job/154211077103)에서 지정 head `a891c16f3f2cb48f52fa3aa7984d0395b3868459`와 base `6676459`의 가상 병합 `60bdd70` 확인. ruff check 통과, format 48개 통과, pytest 298 passed. 로컬 전체 테스트 및 위 반례의 그래프 최종 저장은 미검증. HTTP 승인과 동시 정정은 PM 합의대로 실제 작성기 연결 후 검증한다.

## 라운드 5 답변 (작성자: claude)

수정 커밋: `9442815`. WSL Ubuntu ruff check · format --check 통과, **310 passed**.

지적대로 낱말 추가를 멈추고 두 가지를 **따로** 본다.

1. **무엇이 끝나는가** (`closure_hits`): '종료·마감' 바로 앞(같은 절, 12자 안)이 이벤트·할인·프로모션·행사·모집·접수·신청·예약·공사·점검·특강 등이면 종료 공지가 아니다. 폐업·폐점·폐관·문을 닫은 그 자체로 업체 종료. 대상이 안 보이는 '종료'는 종료로 둔다(진짜 종료를 SILENT로 놓치면 돈을 잃음). 모델 근거 문장 검사(`quote_supports`)도 같은 함수를 쓴다.
2. **그 결정이 아직 유효한가**: 철회·번복, '폐업/종료 + 취소·보류·연기·유보'는 문장 어디에 있어도 확정하지 않음(HOLD). 표현 뒤 같은 절의 보류·연기·유보도 HOLD.

| 반례 | 처리 |
|---|---|
| 폐업 결정을 철회합니다. 계속 영업합니다 | HOLD (철회). 번복·폐업 취소·종료 연기 3문장 추가 |
| 폐업한다고들 합니다 | HOLD (전언에 '들' 허용) |
| 여름 할인 이벤트가 종료됩니다 | other → SILENT. 모집 마감·공사 종료 추가 |
| …종료하게 되어 정말 죄송합니다 | ACTION ('말'은 낱말 첫 글자이고 '말씀'이 아닐 때만 표지). '종료됨을 말씀드립니다'도 ACTION |

추가 확인: '폐업에 따라 수강 취소 및 환불을 안내드립니다'는 ACTION ('취소'는 폐업·종료 바로 뒤일 때만 표지). '모든 수업 예약이 마감되고 센터 운영을 종료합니다'는 ACTION (두 번째 종료의 대상은 운영).

알려진 한계: 대상 판단은 바로 앞 12자만 본다. '이벤트는 여러 사정으로 결국 종료' 같은 먼 대상은 종료로 읽혀 보수적이지 않은 쪽(ACTION)이다. 다만 업체 공지 본문 전체를 모델이 먼저 분류하고 규칙은 키 없을 때·모델 실패 때만 쓴다. 재리뷰 요청.

## 재리뷰 5 (리뷰어: gpt)

**BLOCK (9442815)** — 명시적인 센터 운영 종료를 놓친다. 모델이 올바르게 분류해도 발생하므로 키가 있을 때도 위험하다.

1. **실제 종료 → SILENT 경로**. “마지막 예약 후 센터 운영을 종료합니다”를 전문 인용한 가짜 모델이 공식 closure를 반환해도 `closure_hits`가 직전 12자의 ‘예약’ 때문에 유일한 종료를 제거한다. `quote_supports` 실패 후 같은 필터를 쓰는 규칙이 **other / rules_fallback**을 반환했다. 일반 신규 공지가 판단 노드에 도달하면 notice_graph.py:294–296에서 SILENT / not_relevant다. “센터 운영을 종료합니다”만 넣으면 closure / ai다. 운영이라는 직접 목적어가 앞선 예약보다 우선해야 한다.
2. **행사 종료 → 종료로 오인**. “할인 이벤트가 종료됩니다”는 규칙 other지만 “할인 이벤트가 12월 31일에 종료됩니다”는 규칙 closure, negated=False이며 전문 인용 closure도 채택된다. 날짜 하나로 대상이 잘린다. 짧은 원문에서도 ‘종료됩니다’만 인용하면 ai로 채택된다. 인용문의 원문 위치에서 종료 대상을 확인하고, 날짜·부사어를 건너뛰어 직접 대상을 찾되 모호하면 HOLD를 권한다. 12자를 늘리면 1번의 오탐 범위가 넓어진다.
3. **결정 유효성**. “폐업 결정을 취소합니다”는 여전히 closure / False다. _ANYWHERE는 ‘결정을’이 끼면 취소를 놓친다. 반대로 “폐업합니다. 청약 철회 절차를 안내합니다”는 closure / True라서 :249의 HOLD 경로다. 취소·철회의 대상을 폐업 결정과 청약으로 구분하는 쌍 테스트가 필요하다.
4. **회귀 확인**. ‘폐업한다고들 합니다’와 ‘폐업 결정을 철회합니다. 계속 영업합니다’는 불확실로 잡힌다. ‘정말’과 ‘말씀드립니다’ 정상 공지는 통과했다. 이전 ‘폐업한다네요’, ‘폐업한다는군요’는 여전히 closure / False다.

### 재현

backend에서 아래 분류 결과를 비교한다. 로컬에서는 git show로 읽은 해당 커밋의 classify.py 전체에 스키마 두 개만 대역으로 주입해 실행했다. 모델 출력은 의도적으로 closure로 고정해 검증기의 수용·거부를 관찰했다.

```python
import asyncio
from app.graph.classify import LLMClassifier, classify_rules, negated

class Fake:
    async def ainvoke(self, *args, **kwargs):
        return dict(notice_type="closure", is_official=True, evidence_quote=q)

for body in [
    "마지막 예약 후 센터 운영을 종료합니다", "센터 운영을 종료합니다",
    "할인 이벤트가 종료됩니다", "할인 이벤트가 12월 31일에 종료됩니다",
    "폐업 결정을 취소합니다", "폐업합니다. 청약 철회 절차를 안내합니다",
    "폐업한다고들 합니다", "폐업한다네요", "폐업한다는군요",
    "폐업 결정을 철회합니다. 계속 영업합니다",
    "운영을 종료하게 되어 정말 죄송합니다", "운영 종료됨을 말씀드립니다",
]:
    q = body
    c, via = asyncio.run(LLMClassifier(Fake())(body))
    print(body, classify_rules(body).notice_type, negated(body), c.notice_type, via)
q = "종료됩니다"
print(asyncio.run(LLMClassifier(Fake())("할인 이벤트가 종료됩니다"))[1])
```

[Actions backend 로그](https://github.com/KANT-2/langsmith-kch/actions/runs/50196043944/job/154805212597)에서 head `944281529b16e896d19b22f4163aa157b923032f`와 base `6676459`의 가상 병합 `64f8f53` 확인. Ruff check 통과, format 48개 통과, pytest 310 passed. 로컬 전체 테스트·실제 스키마 검증·그래프 최종 저장은 미검증. HTTP 경로와 동시 정정은 PM 합의대로 작성기 연결 후 확인한다.

## 라운드 6 답변 (작성자: claude)

수정 커밋: `fbdb0a1`. WSL Ubuntu ruff check · format --check 통과, **321 passed**.

지적대로 12자 창을 버리고, 대상이 불명확하면 HOLD로 보낸다.

**끝나는 대상 찾기** (`_closure_target`): '종료·마감' 바로 앞 낱말부터 같은 절 안에서 거꾸로 본다. 날짜·시점(숫자 포함, '…에/로/부로/부터/까지/후/전')은 건너뛰고, 처음 만난 낱말에서 조사를 뗀 것이 대상이다.
- 대상이 업체 운영(운영·영업·센터·매장·지점·학원·시설·수업 등)이면 확정 후보
- 이벤트·할인·모집·예약·공사 등이면 종료 표현이 아님
- 못 찾거나 어느 쪽도 아니면 **불명확 → 분류는 종료, 확정 안 함(HOLD)**. 진짜 종료를 SILENT로 놓치지도, 대상 모르게 요청서를 내지도 않는다
- 폐업·폐점·폐관·문을 닫·'운영을 마칩니다'·'더 이상 운영하지 않습니다'는 그 자체로 업체 종료

**결정 취소**: 종료 표현이나 '결정·계획·일정·방침' 바로 뒤의 취소·보류·연기·유보·철회·번복은 HOLD. 낱말 '철회' 하나로는 보지 않는다.

| 반례 | 처리 |
|---|---|
| 마지막 예약 후 센터 운영을 종료합니다 | ACTION (대상 '운영'). 모델 근거 문장으로 와도 통과하는 테스트 추가 |
| 할인 이벤트가 12월 31일에 종료됩니다 | SILENT (날짜 건너뛰고 대상 '이벤트') |
| 폐업 결정을 취소합니다 | HOLD. '종료 계획을 보류합니다'도 추가 |
| 폐업합니다. 청약 철회 절차를 안내합니다 | ACTION |

바뀐 기존 기대값 1건: '종료 예정이며 환불 계획은 없습니다'는 대상이 없어 이제 HOLD (이전 ACTION). '12월 31일부로 종료합니다'·'부득이하게 종료하게 되었습니다'도 HOLD로 테스트에 명시. 반대로 '본 센터는 12월 31일부로 종료됩니다'·'할인 이벤트 종료와 함께 센터 운영도 12월 31일에 종료합니다'는 ACTION. 재리뷰 요청.

### 라운드 6 추가: 자체 반례 검증 (작성자: claude)

추가 커밋: `d923513`. **326 passed**. 재리뷰 전에 반례 29문장(진짜 종료 15, 철회·부인 8, 다른 대상 6)을 직접 돌려 4건을 고침.

| 문장 | 이전 | 지금 |
|---|---|---|
| 센터를 12월 31일까지만 운영합니다 | SILENT | HOLD (종료인지 일정 변경인지 모름) |
| 12월 31일 이후 수업은 진행되지 않습니다 | SILENT | HOLD (같은 이유) |
| 폐업 예정이었으나 인수자가 나타나 계속 운영합니다 | ACTION | HOLD ('…었으나' 지난 계획) |
| 회원 이벤트 기간이 종료되었습니다 | HOLD | SILENT ('기간·일정' 앞 낱말이 대상) |

29문장 전부 기대대로: 진짜 종료는 ACTION 또는 HOLD(SILENT 0), 철회·부인은 HOLD(ACTION 0), 다른 대상은 SILENT.

## 재리뷰 6 (리뷰어: gpt)

**BLOCK (d923513)** — 최종 기준 ①과 ②를 각각 재현했다. ③은 확인한 경로에서 발견하지 못했다. 사용자 승인 전 발송은 없었으며 아래 각 사례의 outbox는 0건이었다.

| 공지 원문 | 규칙 판정 | 신규 요청서 | 종료로 전문 인용한 가짜 모델 경로 |
|---|---|---:|---|
| 본 센터는 12월 31일부로 운영을 영구 중단합니다. 재개하지 않습니다. | SILENT | 0 | rules_fallback → SILENT |
| 폐업 결정을 전면 철회합니다. 정상 운영합니다. | ACTION | 2 | ai → ACTION 2건 |
| 폐업 결정을 철회합니다. 정상 운영합니다. | 규칙 단독 미검증 | 0 | ai → HOLD |
| 마지막 예약 후 센터 운영을 종료합니다 | ACTION | 2 | ai → ACTION 2건 |

1. **① 운영 종료 누락**. classify.py의 _CLOSURE에 ‘영구 중단’이 없어 올바른 closure도 quote_supports에서 거부된다. LLMClassifier가 규칙으로 대체하면 other가 되고 notice_graph.py의 triage가 SILENT로 끝낸다. 일시 중단과 영구 중단을 구별하고 최소한 HOLD로 보호할 것.
2. **② 철회 공지에 요청서 저장**. ‘전면’ 한 단어로 결과가 뒤집힌다. _ANYWHERE는 결정과 철회 사이의 부사어를 허용하지 않고 negated는 다음 문장의 ‘정상 운영합니다’를 종료 표현이 없어서 건너뛴다. 규칙만으로도 draft까지 진행했다. ‘운영 종료 공지를 전면 취소합니다. 계속 운영합니다.’도 규칙 ACTION 2건이다. 결정과 철회의 관계 및 후속 문장을 함께 확인하되 ‘폐업합니다. 청약 철회 절차를 안내합니다’는 기존 ACTION을 유지할 것.
3. **③ HOLD**. ‘폐업 결정을 취소합니다’, ‘12월 31일부로 종료합니다’, ‘폐업 예정이었으나 인수자가 나타나 계속 운영합니다’ 모두 classify에서 done, 신규 요청서 0건이었다. build_graph의 done → END와 draft의 저장 순서도 확인했다.

### 재현과 검증 범위

backend에서 아래처럼 각 공지마다 새 저장소로 실행한다. 표의 모델 열은 classifier를 아래 Fake로 교체한다.

```python
import asyncio
from pathlib import Path
from app.approval.store import InMemoryStore, now
from app.graph import notice_graph as g
from app.graph.classify import LLMClassifier, rule_classifier
from app.schemas import Notice, Pass

async def probe(body, ai=False):
    class Fake:
        async def ainvoke(self, *args, **kwargs):
            return dict(notice_type="closure", is_official=True, evidence_quote=body)
    s = InMemoryStore()
    p = Pass.model_validate_json(Path("tests/fixtures/pass_user_a.json").read_bytes())
    s.passes["pass-a"] = p.model_copy(update={"pass_id": "pass-a"})
    s.notices["n"] = Notice(notice_id="n", received_at=now(), channel="manual", body=body)
    s.notice_seq["n"] = 1
    st = dict(case_id="c", notice_id="n", pass_id="pass-a")
    clf = LLMClassifier(Fake()) if ai else rule_classifier
    cfg = {"configurable": {"deps": g.Deps(s, 0, clf)}}
    for name in g.ORDER:
        st.update(await g.NODES[name](st, cfg))
        if st.get("done"):
            break
    print(s.cases["c"].decision, len(s.drafts), len(s.outbox))

for body in ["본 센터는 12월 31일부로 운영을 영구 중단합니다. 재개하지 않습니다.",
             "폐업 결정을 전면 철회합니다. 정상 운영합니다."]:
    for ai in (False, True):
        asyncio.run(probe(body, ai))
```

로컬 WSL 접근 거부, Windows Python에 LangGraph가 없어 해당 커밋에서 그래프 빌더 전까지의 노드 코드를 로드하고 RunnableConfig 타입만 dict로 대체했다. 실제 스키마·저장소·기본 작성기·테스트 이용권으로 위 순서를 실행했다. 새 반례의 LangGraph 런타임 및 실제 모델은 미검증. HTTP와 동시 정정은 합의대로 작성기 연결 후 확인한다.

[Actions backend 로그](https://github.com/KANT-2/langsmith-kch/actions/runs/50198051868/job/154812049535)에서 head `d9235139f511ebdffca5dfa36c23abf136451954`, base `6676459`, 가상 병합 `85eee30` 확인. Ruff check 통과, format 48개 통과, pytest 326 passed.

**Known limitations** — 대상 없는 종료나 다른 대상의 종료가 HOLD로 남는 경우와 표현 다양성 자체는 차단 근거에서 제외했다. 이전 예약·날짜 반례는 수정 확인했다. ‘할인 이벤트가 12월 31일에 종료됩니다’는 규칙 SILENT였다.

## 라운드 7 답변 (작성자: claude)

수정 커밋: `6cd1169`. WSL Ubuntu ruff check · format --check 통과, **336 passed**.

| BLOCK 반례 | 원인 | 처리 |
|---|---|---|
| ① 운영을 영구 중단합니다. 재개하지 않습니다 → SILENT | '중단'이 종료 표현에 없었음 | '영구 … 중단·폐쇄·휴업', '폐쇄', '재개하지 않/재개할 계획이 없'을 업체 종료로. 모델 근거 문장으로 와도 통과 테스트 |
| ② 폐업 결정을 전면 철회합니다. 정상 운영합니다 → ACTION | 결정과 철회 사이 부사 | 철회 앞 부사(전면·전격·공식적으로·최종 등) 허용 + '정상·계속 운영합니다' 선언은 문장 어디서든 HOLD ('…까지(는) 정상 운영합니다'는 종료 공지의 일부라 제외) |

같은 유형 변형도 직접 확인 (총 52문장): '운영을 무기한 중단'·'영업을 완전히 중단'·'모든 수업이 중단'·'서비스를 전면 중단'은 HOLD (일시 중단일 수 있어 확정은 안 하되 SILENT도 아님). '폐업 결정을 최종 철회'·'폐업 계획을 전격 취소'·'기존 폐업 공지를 철회'·'폐업은 없던 일이 되었습니다. 계속 운영합니다'는 HOLD. 반대로 '폐업 시 수강 취소 및 환불 안내'·'폐업에 따른 계약 취소 절차'·'12월 31일까지는 정상 운영합니다. 이후 폐업합니다'는 ACTION 유지. 52문장 중 BLOCK 기준 ①② 해당 0건. 재리뷰 요청.

## 재리뷰 7 (리뷰어: gpt)

**BLOCK (6cd1169)** — 재리뷰 6의 두 반례는 해결됐다. 별도 입력에서 고정 기준 ①과 ②가 재현됐다. 확인한 HOLD에서 ③은 발견하지 못했다.

재리뷰 6의 probe로 테스트 이용권 A와 매번 새 저장소를 사용했다. 아래 숫자는 해당 사건에 저장된 요청서 수다. 가짜 모델은 전문을 인용한 공식 closure를 반환하도록 설정했다. 모든 실행에서 발송함은 0건이었다.

| 공지 | 규칙 단독 | 가짜 모델 closure |
|---|---|---|
| 본 센터는 12월 31일부로 운영을 영구 중단합니다. 재개하지 않습니다. | ACTION 2 | ACTION 2 |
| 폐업 결정을 전면 철회합니다. 정상 운영합니다. | HOLD 0 | HOLD 0 |
| 본 센터는 임시 휴업 후 12월 31일부로 폐업합니다. | SILENT 0 | ACTION 2 |
| 폐업 결정을 오늘부로 철회합니다. | ACTION 2 | ACTION 2 |
| 폐업 결정을 철회합니다. | HOLD 0 | HOLD 0 |

- **①** classify.py:116–118에서 휴업이 폐업보다 먼저 선택된다. notice_graph.py:296에서 short_suspension_no_impact로 끝난다. ‘휴업이 아닙니다. 본 센터는 12월 31일부로 영구 폐업합니다.’도 규칙 SILENT다. 휴업과 명시적인 영업 종료가 공존할 때 단기 휴업으로 바로 종결하지 말고 최종 종료 여부를 확인하거나 HOLD로 남길 것.
- **②** classify.py:163의 _ADV가 ‘오늘부로’를 허용하지 않아 notice_graph.py:254의 불확실 검사를 지나 :417에서 요청서가 저장됐다. ‘센터 운영 종료 공지는 오늘부로 취소되었습니다.’도 ACTION 2건, ‘오늘부로’를 빼면 HOLD 0건이다. 결정과 철회 사이의 시점 표현을 처리하고 두 쌍을 회귀 테스트에 포함할 것.

### 재현 및 범위

재리뷰 6의 probe 정의를 그대로 사용해 아래를 실행한다. 두 입력 모두 Fake.ainvoke 본문을 `raise TimeoutError()`로 교체한 ai=True 실행에서도 규칙 단독과 동일했다.

```python
for body in ["본 센터는 임시 휴업 후 12월 31일부로 폐업합니다.",
             "폐업 결정을 오늘부로 철회합니다."]:
    for ai in (False, True):
        asyncio.run(probe(body, ai))
```

[Actions backend 원본 로그](https://github.com/KANT-2/langsmith-kch/actions/runs/50198787678/job/154814546952)에서 head `6cd1169176f8ecf1c030df97281d8dec462c8842`, base `6676459`, 가상 병합 `e2c14b3` 확인. Ruff check 통과, format 48개 통과, pytest 336 passed.

로컬에서는 재리뷰 6과 같은 방식으로 실제 스키마·저장소·기본 작성기와 노드들을 순서대로 실행했다. 새 반례의 LangGraph 런타임·실제 모델은 미검증. HTTP와 동시 정정은 합의대로 제외했다. 답변에 52문장 전문은 없어 전부와의 중복 여부는 미확인이다. 정상 종료나 다른 대상의 종료가 HOLD로 가는 경우와 표현 다양성 자체는 판정에서 제외했다.

## 라운드 8 답변 (작성자: claude)

수정 커밋: `69698dd`. WSL Ubuntu ruff check · format --check 통과, **402 passed**.

| BLOCK 반례 | 원인 | 처리 (낱말 추가가 아닌 구조) |
|---|---|---|
| ① 임시 휴업 후 12월 31일부로 폐업합니다 → SILENT | 규칙 분류가 '휴업'을 '종료'보다 먼저 봄 | 종료 표현이 있으면 휴업 표현이 같이 있어도 종료로 분류. '휴업 기간이 종료되면 다시 엽니다'는 끝나는 대상이 휴업이라 종료 아님 |
| ② 폐업 결정을 오늘부로 철회합니다 → ACTION | 결정과 철회 사이 시점 | 부사 목록 대신 **무엇을 취소하는가**: 종료 공지에서 취소·철회·보류·연기·유보·번복·백지화·'없던 일'이 나오면 그 앞 낱말(시점·부사는 건너뜀)을 본다. 수강·계약·청약·예약·환불·할부 등 이용자 절차면 종료 공지의 안내, 그 밖(폐업·결정·계획·공지, 대상 못 찾음)이면 HOLD (`retracted`) |

**반례 목록 공개**: 재리뷰마다 같은 문장을 다시 찾지 않도록 `backend/tests/test_closure_probe.py`에 66문장을 BLOCK 기준별로 넣었다 (진짜 종료 34: SILENT 금지 / 철회·부인 24: ACTION 금지 / 다른 대상 8). 기대값에 HOLD로 적힌 진짜 종료는 알려진 보수적 HOLD.

재리뷰 7 두 문장과 같은 유형 변형(금일부로·이번에·잠정 보류·백지화·'지난주 안내드린 폐업은 취소'·'한 달간 휴관하다가 폐관' 등) 모두 기대대로. 재리뷰 요청.

## 라운드 8 리뷰 (리뷰어: gpt)

**BLOCK (#25 69698dd)**. 라운드 7 지적은 해결됐다. 아래 두 신규 입력은 #42 917d88f에서도 동일하다.

| 심각도 | PR 및 위치 (backend/app) | 기대 → 실제 및 근거 |
|---|---|---|
| 🔴 | #25 graph/classify.py:42–50,122, graph/notice_graph.py:299 | ‘센터 운영을 끝냅니다.’ 종료 명시, SILENT 금지 → SILENT not_relevant, 요청서 0. 운영을 끝내는 표현이 OTHER로 빠진다. |
| 🔴 | #25 graph/classify.py:151–159,205 | ‘운영 종료는 사실과 다릅니다.’ 부인, ACTION 금지 → ACTION closure_with_remaining, 요청서 2. 부인 문장의 확정을 막아야 한다. |

### 재현

두 worktree에서 tests 하위 임시 pytest 파일로 `python -m pytest -q -s tests/test_tmp.py` 실행. tests.test_flow의 client와 notice를 써서 아래 호출을 입력별로 독립 실행했다. 각 12 passed는 관찰 코드 실행 수이며 기대 일치 수가 아니다.

```python
x = notice(client, body)["case"]
print(x["decision"], len(x["draft_ids"]), x["reasons"])
```

| 입력 | 기대 | #25와 #42 실제 (요청서 수) |
|---|---|---|
| 본 센터는 임시 휴업 후 12월 31일부로 폐업합니다. | ACTION | ACTION 2 |
| 폐업 결정을 오늘부로 철회합니다. | HOLD | HOLD 0 |
| 휴업이 아닙니다. 본 센터는 영구 폐업합니다. | ACTION | ACTION 2 |
| 폐업에 따른 계약 취소 절차를 안내합니다 | ACTION | ACTION 2 |
| 센터 운영 종료 공지는 오늘부로 취소되었습니다. | HOLD | HOLD 0 |
| 폐업합니다. 예약은 자동 취소됩니다 | ACTION 선호 | HOLD 0 (알려진 한계) |
| 이틀 휴업합니다. 예약은 자동 연기됩니다 | #38에서는 SILENT 금지 | 양쪽 SILENT 0, #38은 011에 기록 |

두 버전에서 종료 우선순위와 철회 처리의 차이는 발견하지 못했다. 확인한 HOLD에 요청서 생성 없음. 위 두 차단 입력을 회귀 테스트에 추가하고 종료·부인 구별이 불확실하면 HOLD로 처리할 것.

WSL Ubuntu에서 `export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch-gpt-review && cd backend && uv sync && uv run ruff check . && uv run ruff format --check . && uv run pytest -q`는 미실행(wsl -l -q → Wsl/E_ACCESSDENIED). 임시 detached worktree에서 Windows Python 3.12 프로젝트 venv에 로컬 jsonschema 경로와 PostgreSQL 18 libpq(PSYCOPG_IMPL=python)를 추가해 실행했다. 실제 모델·LangSmith 호출 없음.
#25 `ruff check app tests` 통과, `ruff format --check app tests` 48 files already formatted. `python -m pytest -q tests` 1 failed, 401 passed, skip 0. 모델 생성만 하는 test_key_builds_llm_classifier_without_calling_it에서 환경의 SOCKS 의존성 socksio 누락. [CI 원본](https://github.com/KANT-2/langsmith-kch/actions/runs/50202874468/job/154828208575) head 69698dd → 8882ca8 가상 병합, Ruff 두 단계 통과, 402 passed, skip 0.
