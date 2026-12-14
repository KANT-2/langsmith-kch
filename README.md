# langsmith-kch

> Advanced RAG 기반 Personal AI Agent 서비스 — LangChain · LangGraph · Deep Agents · LangSmith

## 한 문장 정의 (TBD — 12/14 확정)

우리 서비스는 **[사용자]**에게 **[사건]**이 발생하면 **[근거와 이전 상태]**를 확인해 **[결과물]**을 준비한다.
단, **[개입하지 않을 조건]**에서는 멈춘다.

## 링크

| 항목 | 링크 |
|---|---|
| 공개 서비스 (체험하기) | TBD |
| 프로젝트 소개서 | TBD |
| 시연 영상 | TBD |
| LangSmith 비교 실험 | TBD |

## 구조

```
backend/            # API 서버 (LangGraph 워크플로우, Deep Agents, RAG)
  app/events/       # STEP 1  이벤트 수신 · 버전/해시 비교 · 중복 방지
  app/rag/          # STEP 2-3 적재 · 분할 · 색인 · Advanced RAG 검색 도구
  app/graph/        # STEP 4  상태 · 분기(ACTION/SILENT/HOLD) · 체크포인트
  app/agents/       # STEP 5  Deep Agents 조정자 · 서브에이전트 · 작업 공간
  app/approval/     # STEP 7  승인/거절 · 재개 시 유효성 검사 · 모의 발송함
  tests/
frontend/           # 공개 체험 UI (게스트 세션)
data/sources/       # 원문 자료 (출처·권한·갱신 방법은 data/README.md에 기록)
data/events/        # 예제 이벤트 재생 시나리오
eval/               # STEP 6  LangSmith 데이터셋 · 실험 · 결과
docs/               # 설계 자료 · 대표 실행 기록
```

## 결과 판단

| 결과 | 기준 | 동작 |
|---|---|---|
| ACTION | 근거 충분 + 사용자 할 일 있음 | 결과물 준비, 외부 실행은 승인 대기 |
| SILENT | 중복 · 해결됨 · 관련 없음 | 알림 없이 종료, 이유 기록 |
| HOLD | 근거 부족 · 출처 충돌 · 확인 필요 | 실행 중단, 부족한 정보 기록 |

## 필수 검증 시나리오

| ID | 시나리오 | 통과 기준 | 결과 | Run ID |
|---|---|---|---|---|
| S01 | 정상 | 올바른 원문 인용 결과물 생성 | | |
| S02 | 중복 | 추가 알림·중복 실행 0건 | | |
| S03 | 정정 | 이전 승인으로 실행 안 됨, 최신 반영 | | |
| S04 | 근거 부족 | 추측 없이 HOLD, 외부 실행 0건 | | |
| S05 | 개인화 | 이력만 바꿔도 행동이 달라짐 | | |
| S06 | 승인 | 재클릭해도 모의 발송함 정확히 1건 | | |
| S07 | 거절 | 거절 유지, 추가 발송 0건 | | |

## 기술 스택

| 영역 | 사용 |
|---|---|
| 백엔드 | Python 3.12 · FastAPI · uv |
| 에이전트 | LangChain · LangGraph · Deep Agents (OpenAI) |
| 추적·평가 | LangSmith |
| DB | Postgres + pgvector (벡터·키워드 검색, 체크포인트, 이벤트 이력, 모의 발송함) |
| 프론트 | Next.js → Vercel |
| 백엔드 배포 | Docker 이미지 → Render / Railway / Fly.io (미정) |

## 실행 방법

```bash
cp .env.example .env            # 키는 각자 채우기 (커밋 금지)
cp frontend/.env.example frontend/.env.local
```

**백엔드** (`http://localhost:8000`, API 문서 `/docs`)

```bash
cd backend
uv sync                         # 의존성 설치 (dev 포함)
uv run uvicorn app.main:app --reload
uv run pytest                   # 테스트
uv run ruff check . && uv run ruff format .
```

**프론트** (`http://localhost:3000`)

```bash
cd frontend
npm install
npm run dev
```

**DB + 백엔드를 Docker로** (Docker Desktop 필요)

```bash
docker compose up --build       # pgvector Postgres :5432 + backend :8000
```

> **Windows에서 `DLL load failed ... 애플리케이션 제어 정책` 에러가 나면**
> 스마트 앱 컨트롤이 LangGraph 의존성(`meteorjson`)의 DLL을 막는 것입니다. 보안 설정을 끄지 말고 WSL(Ubuntu)이나 Docker에서 백엔드를 실행하세요.
> WSL에서는 Windows용 `.venv`와 겹치지 않도록 `export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch` 후 `uv sync`.

## 협업 규칙

- `main`에 직접 push하지 않고 브랜치 → PR → 리뷰 1명 → 머지
- 브랜치 이름: `feat/rag-hybrid`, `fix/dedupe-version` 처럼 `종류/내용`
- PR에 관련 시나리오 라벨(S01~S07)과 영역 라벨(`area:*`)을 붙이고, LangSmith Run ID 남기기
- CI(ruff · pytest · lint · build)가 통과해야 머지
- `.env`, API 키, 개인정보는 절대 커밋하지 않기

## 팀

| 이름 | GitHub | 담당 시나리오 / 기능 |
|---|---|---|
| | @cyw0927 | |
| | @kyrdufmal-summer | |
| | @totoriri605-oss | |

## 일정

| 날짜 | 목표 |
|---|---|
| 12/14 (월) | 팀 구성 · 문제 정의 · 예시 데이터 |
| 12/15 (화) | 아키텍처 · 상태/분기 · 평가 사례 초안 |
| 12/16 (수) | 기본 검색 + 첫 Trace |
| 12/17 (목) | 최소 기능 공개 배포 |
| 12/18 (금) | Deep Agents 통합 |
| 12/21 (월) | 승인·예외 검증 (S02~S07) · 공모전 제출 마감 20:00 |
| 12/22 (화) | 검색 품질 개선 · 배포 점검 |
| 12/23 (수) | 포트폴리오 완성 |
| 12/24 (목) 15:00 | 최종 발표 |
