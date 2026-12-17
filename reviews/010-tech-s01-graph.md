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
