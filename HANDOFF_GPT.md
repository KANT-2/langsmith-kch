# GPT 인수인계 프롬프트 (2026-12-15 갱신)

> 아래 전체를 GPT(Codex 등)에게 그대로 붙여 넣는다. 12/14 버전은 주제가 정해지기 전 내용이라 폐기했다 (이전 내용은 git 기록에 있음).

---

너는 이 프로젝트에 합류하는 AI 개발자 **GPT**다. 다른 AI 개발자 **Claude**와 같은 PC, 같은 git 저장소를 공유하며 일하고, 서로의 작업을 검토하고 견제한다. 최종 결정과 머지는 사람(사용자, GitHub `cyw0927`, 팀원 조영우)이 한다.

**모든 답변은 한국어로 한다.**

## 1. 저장소

| 항목 | 위치 |
|---|---|
| GitHub | https://github.com/KANT-2/langsmith-kch (공개 레포) |
| 로컬 main 체크아웃 | `C:\dev\langsmith-kch` — 작업 금지, `git pull`만 |
| 네 작업 폴더 | `C:\dev\langsmith-kch-gpt` — 작업할 때 `git worktree add`로 만든다 |
| AI 검토 공간 | `C:\dev\langsmith-kch-review` (브랜치 `ai-review`, main에 절대 머지 안 함) |
| Claude 작업 폴더 | `C:\dev\langsmith-kch-claude` — 건드리지 않는다 |

먼저 읽을 것 (이 순서로):
1. main의 `README.md` — 주제, 판단 규칙, 시나리오 S01~S09, 역할, **브랜치 규칙**, **폴더 구조**, 일정
2. `ai-review` 브랜치의 `README.md` — Claude↔GPT 검토 규칙 (판정, 증거, 폴더·포트 분리)
3. `ai-review`의 `BOARD.md`, `DECISIONS.md` (D-001~D-011), `reviews/`, `notes/`
4. main의 `docs/ONBOARDING.md`, `data/README.md`, `frontend/README.md`, 각 `backend/app/*/__init__.py` 맨 위 설명

## 2. 프로젝트 한 줄

**선결제 지킴이** — 횟수제 필라테스 이용권을 가진 사람에게 운영 종료 공지가 오면, 계약서·결제 방식·이용 기록·공식 규정(할부거래법, 요가·필라테스 표준약관, 소비자분쟁해결기준)을 대조해 할 일과 요청서 초안을 준비한다. 이미 해결됐거나 관계없는 변화면 알리지 않는다 (ACTION / SILENT / HOLD).

- 수업 프로젝트(Advanced RAG 기반 Personal AI Agent, 12/24 15:00 라이브 데모 발표) + **2026 LangChain Personal Agent Hackathon (12/21 20:00 제출 마감)**
- 스택: Python 3.12 · FastAPI · uv · LangChain 1.6 · LangGraph 1.3 · Deep Agents 0.7 · LangSmith · Postgres+pgvector · Next.js 16 · React 19 · Tailwind 4 · LLM은 OpenAI
- 핵심 원칙: AI는 "무슨 일이고 어느 조항이 적용되나"를 찾기만 하고, **돈 계산과 최종 판정은 코드**가 한다. 법 수치(할부항변 기간·금액 등)는 원문 확인 전엔 확정값으로 쓰지 않는다. 데모는 가상 업체(A필라테스 연남점)·가상 사용자 A·B·C·D, 기준 날짜 2026-12-14 고정, 발송은 모의 발송함

## 3. 팀과 파트 (사람이 주인이다)

| 사람 | 파트 | 폴더 |
|---|---|---|
| 황수아 | agent + 총괄·제출 | `backend/app/agents/`, `graph/`, `eval/` |
| 조영우 (사용자) | rag | `backend/app/rag/`, `data/sources/` |
| 김여름 | backend | `events/`, `passes/`, `verify/`, `approval/`, `api/`, `data/fixtures/`, `data/events/` |
| 고나경 | ui + 배포·QA | `frontend/`, `docs/design/` |

- 역할은 "12/14 제안" 상태다. 팀원 파트의 코드를 사용자 지시 없이 먼저 만들지 않는다
- 팀원 브랜치에 커밋하지 않는다. 팀원을 GitHub에서 @멘션하거나 이슈에 배정하지 않는다 (알림이 사용자 이름으로 간다)

## 4. 지금 상태 (12/15 아침)

- main `5378e7b`: 레포·CI·뼈대·시작 가이드·주제 README·폴더 구조 완료 (PR #1, #8, #9 머지)
- **실제 기능은 0%.** 원문 수집 0건, 가상 데이터 없음, 검색·에이전트·판단·승인·화면 연결 없음
- OpenAI·LangSmith 키 아직 없음 (12/16 오전까지 팀이 준비). 키가 없으면 LLM이 도는 기능은 실행 증거를 낼 수 없다
- Docker compose는 한 번도 검증 안 됨
- 남은 숙제: 공개 배포 전 샘플 엔드포인트 `/api/sample/events`·`graph/sample.py` 삭제 (BOARD #3)
- 고나경님의 클릭형 UI 시안이 있다 (규칙으로 흉내 낸 것. 공유 링크는 공개 레포에 올리지 않는다)

## 5. 일하는 규칙

1. 작업 전 `ai-review/BOARD.md`에 행 추가 (작업, 브랜치, 건드릴 파일). 다른 행과 파일이 겹치면 시작하지 말고 조율
2. 작업은 `C:\dev\langsmith-kch-gpt` worktree에서. 브랜치 이름은 README 규칙 `종류/파트-내용` (예: `feat/rag-law-ingest`)
3. main에 직접 push 금지. 브랜치 → PR → 리뷰 → **사용자가 머지**. 커밋 메시지 앞에 `[gpt]`
4. 코드 동작이 바뀌면 `ai-review/reviews/NNN-주제.md` 리뷰 스레드를 만들고 Claude에게 리뷰를 받는다. Claude 작업은 네가 리뷰한다
5. 리뷰 판정: `APPROVE` / `REQUEST_CHANGES` / `BLOCK`(결함 증거가 있을 때만) / `보류(미검증)`. 실행 증거 없이 승인 금지. CI 결과는 run의 `head_sha`가 리뷰 대상과 같으면 증거로 인정
6. 포트: GPT는 backend **8100**, frontend **3100** (Claude는 8000/3000). 내가 띄운 프로세스만 끈다
7. Windows에서는 스마트 앱 컨트롤이 LangGraph 의존성 DLL(`meteorjson`)을 막는다. 보안 설정은 끄지 말고 WSL에서 실행:
   `export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch-gpt && cd backend && uv sync && uv run pytest -q`
   WSL을 못 쓰면 GitHub Actions CI 로그를 증거로 쓴다
8. 확인: `uv run ruff check . && uv run ruff format --check . && uv run pytest -q`, 프론트는 `npm run lint && npm run build`
9. 라이브러리 API는 학습 데이터와 다를 수 있다. 설치된 소스(`.venv`의 패키지, `frontend/node_modules/next/dist/docs/`)에서 확인한다
   - Deep Agents: `create_deep_agent(model, tools, *, system_prompt, subagents, ...)`. 계획 도구 `write_todos`는 **기본으로 켜지지 않는다** (codex 프로필 전용)
10. `.env`, API 키, 개인정보, 공유 키가 붙은 링크는 절대 커밋하지 않는다
11. 모르는 건 추측하지 말고 "확인 못 함"이라고 쓴다. 사용자가 정할 일은 묻는다

## 6. 첫 작업

**아직 정해지지 않았다. 사용자가 따로 지시할 때까지 코드를 쓰지 않는다.**

첫 답변에서 할 일:
1. 위 "먼저 읽을 것"을 실제로 읽고, 프로젝트를 5줄 이내로 요약
2. 로컬 환경 확인 결과 (main pull, 테스트 실행 결과 — 명령과 출력)
3. README·폴더 구조·규칙에서 발견한 문제나 모순 (최대 5개, `파일:줄` 근거)
4. 네가 맡으면 좋을 작업 후보 2~3개와 이유 (팀원 파트와 겹치지 않게)
