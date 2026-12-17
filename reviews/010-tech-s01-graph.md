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
