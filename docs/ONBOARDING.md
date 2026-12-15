# 팀원 시작 가이드

처음 합류했을 때 이 문서 순서대로 하면 **30분 안에 로컬에서 샘플이 돌아가는 것**까지 확인할 수 있습니다.
막히면 아래 [막혔을 때](#7-막혔을-때)를 보세요.

---

## 0. 이 프로젝트는 뭔가

**사용자가 매번 직접 확인하던 일 하나를, 무언가 바뀌었을 때만 대신 확인하고 다음 할 일까지 준비해 주는 AI 비서**를 만듭니다.
핵심은 언제 **도와야(ACTION)** 하고, 언제 **조용히(SILENT)** 있고, 언제 **판단을 보류(HOLD)**하는지입니다.

- 수업: 프로젝트(4) Advanced RAG 기반 Personal AI Agent — **12/24(목) 15:00 최종 발표** (공개 URL 라이브 데모)
- 공모전: 2026 LangChain Personal Agent Hackathon — **12/21(월) 20:00 제출 마감** (수업보다 빠름)
- 필수 기술 4개: LangChain(검색) · LangGraph(판단 흐름) · Deep Agents(복합 작업) · LangSmith(추적·평가)
- 필수 시나리오 7개(S01~S07), 일정, 판단 기준표는 [README](../README.md)에 있습니다

## 1. 계정 준비

| 할 일 | 방법 | 비고 |
|---|---|---|
| GitHub 접근 | 이미 KANT-2 조직 멤버라 따로 초대 없이 바로 됩니다 | https://github.com/KANT-2/langsmith-kch |
| LangSmith 가입 | https://smith.langchain.com 무료 가입 → Settings → API Keys에서 키 발급 | 키는 **본인만** 보관 (채팅·커밋 금지) |
| OpenAI 키 | 팀 공용 키를 쓸지, 누가 관리할지 미정 | 오늘 할 일 이슈에서 결정 |

## 2. 설치할 것

| 도구 | 버전 | 설치 |
|---|---|---|
| Git | 최신 | https://git-scm.com |
| Python | **3.12** | https://www.python.org/downloads/ (3.13 이상 아님) |
| uv | 최신 | Mac/Linux/WSL: `curl -LsSf https://astral.sh/uv/install.sh \| sh` · Windows: `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"` 또는 `python -m pip install --user uv` |
| Node.js | 24 | https://nodejs.org |
| (Windows만) WSL Ubuntu | — | PowerShell 관리자: `wsl --install -d Ubuntu` → 재부팅. 아래 4장 참고 |

## 3. 받아서 실행하기

```bash
git clone https://github.com/KANT-2/langsmith-kch.git
cd langsmith-kch
cp .env.example .env                              # 키는 나중에 채움. 지금은 비워 둬도 샘플은 돈다
cp frontend/.env.example frontend/.env.local
```

**백엔드** (터미널 1)

```bash
cd backend
uv sync                                  # 의존성 설치 (처음 한 번, 1~2분)
uv run pytest -q                         # → "8 passed" 가 나오면 정상
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs 에서 API 확인
```

**프론트** (터미널 2)

```bash
cd frontend
npm install
npm run dev                              # http://localhost:3000
```

**동작 확인:** http://localhost:3000 에서

1. [사건 보내기] → **ACTION** (근거가 있고 할 일이 있음)
2. 같은 내용으로 한 번 더 → **SILENT** (이미 처리한 사건)
3. 버전을 2로 올려서 보내기 → **ACTION** (새 버전은 다시 판단)
4. 원문을 비우고 새 사건 ID로 보내기 → **HOLD** (근거 부족)

여기까지 되면 세팅 끝입니다. 지금 화면은 **세팅 확인용 샘플**이라 LLM 없이 규칙으로만 판단합니다. 주제가 정해지면 교체합니다.

## 4. Windows 사용자 주의

백엔드 테스트에서 이런 에러가 나면:

```
ImportError: DLL load failed while importing meteorjson: 애플리케이션 제어 정책에서 이 파일을 차단했습니다.
```

Windows **스마트 앱 컨트롤**이 LangGraph 의존성의 DLL을 막는 것입니다. **보안 설정을 끄지 말고** 백엔드만 WSL(Ubuntu)에서 실행하세요. 프론트는 Windows에서 그대로 돌려도 됩니다.

```bash
# WSL Ubuntu 터미널에서
curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.bashrc
cd /mnt/c/<레포를 clone한 경로>/backend          # 예: /mnt/c/dev/langsmith-kch/backend
export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch   # Windows 쪽 .venv와 섞이지 않게
uv sync && uv run pytest -q
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000     # Windows 브라우저의 localhost:8000 으로 접속됨
```

Mac이나 이 에러가 안 나는 Windows는 3장 그대로 하면 됩니다.

## 5. 작업하는 법

```
이슈 고르기(또는 만들기) → 자기에게 Assign → 브랜치 → 작업·테스트 → PR → 리뷰 1명 → 머지
```

- **main에 직접 push하지 않습니다.** 항상 브랜치 → PR
- 브랜치 이름: `종류/파트-내용` — 파트는 `pm` · `tech` · `data` · `ui` 중 자기 역할 ([README 브랜치 규칙](../README.md#브랜치-규칙))
  예) `feat/tech-schemas`, `feat/pm-precheck-branch`, `feat/data-hybrid-search`, `fix/ui-consult-table`
- PR에 라벨 붙이기: 영역(`area:rag`, `area:graph`, …)과 관련 시나리오(`S01 정상` ~ `S07 거절`)
- PR 템플릿의 체크 항목 채우기: 테스트 통과, **LangSmith Run ID**(LLM이 도는 기능이면), 키·개인정보 미포함
- CI(ruff · pytest · eslint · build)가 초록불이어야 머지합니다. 로컬에서 미리:
  `cd backend && uv run ruff check . && uv run ruff format . && uv run pytest -q`
- 자기가 한 일은 [`docs/CONTRIBUTIONS.md`](CONTRIBUTIONS.md)에 적습니다 (발표·평가에서 **개인별 기여**를 확인합니다)
- **절대 커밋 금지:** `.env`, API 키, 토큰, 개인정보. 실수로 올렸으면 바로 팀에 알리고 키를 재발급하세요

## 6. 폴더 지도

폴더별 담당자는 [README 폴더 구조](../README.md#폴더-구조)에 있습니다. 각 `backend/app/*/__init__.py` 맨 위에 그 폴더에 들어갈 파일 목록을 적어 뒀습니다.

| 폴더 | 무엇이 들어가나 | 발제 STEP |
|---|---|---|
| `backend/app/events/` | 공지 수신, 장부(해시·버전 비교), 사전 차단 | 1 |
| `backend/app/passes/` | 이용권·계약서·결제·이용 기록 조회 도구 | 1 |
| `backend/app/rag/` | 법·규정 원문 적재·청킹·색인, 검색 도구 | 2–3 |
| `backend/app/graph/` | LangGraph 흐름과 ACTION/SILENT/HOLD 분기 (지금은 샘플) | 4 |
| `backend/app/agents/` | Deep Agents 메인 + 하위 3개 | 5 |
| `backend/app/verify/` | 금액 계산·할부 요건·인용·버전 확인 (코드가 확정) | 5 |
| `backend/app/approval/` | 승인·거절, 모의 발송함 | 7 |
| `backend/app/api/`, `schemas/` | HTTP·SSE 라우터, 팀 공용 데이터 모양 | — |
| `frontend/` | 화면 ([frontend/README.md](../frontend/README.md)) | — |
| `data/` | 원문 자료(`sources/`), 가상 데이터(`fixtures/`), 시나리오(`events/`) — [data/README.md](../data/README.md) | 1–2 |
| `eval/` | LangSmith 데이터셋·실험·결과 | 6 |
| `docs/` | 설계 자료, 대표 실행 기록, 기여 기록 | — |

## 7. 막혔을 때

1. 에러 메시지 전체를 복사해서 **이슈를 만드세요** (버그 템플릿). 재현 방법과 OS를 적어 주면 됩니다
2. 급하면 팀 채팅에 이슈 링크를 공유
3. Docker(`docker compose up`)는 아직 검증되지 않았습니다. 안 되면 무시하고 3장 방식으로 하세요

## 8. AI 개발자에 대해

이 레포에서는 사람 팀원 외에 **AI 두 개(Claude, GPT)**가 같이 작업합니다.

- AI가 만든 커밋에는 `Co-Authored-By: Claude …` 또는 `Co-Authored-By: GPT …`가 붙습니다
- AI 작업도 똑같이 브랜치 → PR로 올라오고, **머지는 사람이 합니다**
- `ai-review` 브랜치는 AI끼리 서로 검토한 기록입니다. 코드가 없으니 **받거나 머지할 필요 없습니다** (궁금하면 GitHub에서 열람만)
- 기여 기록에는 사람이 한 일과 AI가 한 일을 구분해 적습니다 (발제의 "기존 자산과 신규 구현 구분")
