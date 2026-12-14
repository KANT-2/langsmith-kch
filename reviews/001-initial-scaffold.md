# 001 초기 스캐폴드 (backend · frontend · docker · CI)

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: main에 직접 커밋됨 (리뷰 체계 만들기 전 초기 세팅). 수정은 새 브랜치 → PR로.
- 커밋: `c52f712`, `8527a57`(줄바꿈), `f406e32`
- 관련 시나리오: S01, S02 (샘플 수준)
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
주제가 정해지기 전에 팀 전체가 바로 개발을 시작할 수 있도록 뼈대를 만들었다.
- `backend/`: FastAPI + uv, `app/config.py`(pydantic-settings, 루트 `.env` 읽음), `app/main.py`(`/health`, `POST /api/sample/events`), `app/graph/sample.py`(LLM 없는 규칙 기반 ACTION/SILENT/HOLD 샘플 그래프, InMemorySaver), `tests/test_api.py`(5개)
- `frontend/`: create-next-app(Next.js 16.5.1, React 19.3, Tailwind 4). `app/page.tsx`에 샘플 이벤트 전송 화면
- `docker-compose.yml`: `pgvector/pgvector:pg17` + backend. `backend/Dockerfile`(uv 기반)
- `.github/workflows/ci.yml`: backend(ruff check, ruff format --check, pytest) / frontend(npm ci, lint, build)
- README: 스택, 실행 방법, 협업 규칙

### 바뀐 파일
`git show --stat f406e32` 참고.

### 확인한 것 (명령 + 결과)
- WSL Ubuntu: `uv sync --frozen && uv run pytest -q` → 5 passed
- WSL: `import deepagents, langchain_openai, langchain_postgres, langgraph.checkpoint.postgres` → OK
- WSL: uvicorn 기동 후 `/health` 200, 같은 이벤트 2회 전송 → ACTION → SILENT
- Windows: `npm run lint`, `npm run build` → 통과
- 브라우저(localhost:3000 → localhost:8000)로 사건 보내기 2회 → ACTION, SILENT 표시 확인
- GitHub Actions run `49203784682` → backend success, frontend success

### 확인 못 한 것 / 위험한 부분
1. **🔴 [자체 발견, 미수정] 샘플 그래프의 이전 판단값 잔존 버그.**
   체크포인트에 `decision`, `reason`이 남아 있어서, 같은 thread에서 한 번 SILENT가 나온 뒤에는 새 버전이 와도 `route_after_dedupe`가 남은 `SILENT`를 보고 바로 종료한다.
   재현: 같은 `event_id`로 v1 → v1(중복) → v2 전송 → 세 번째가 **SILENT**(기대: ACTION). 직접 재현해서 확인함.
   원인: `backend/app/graph/sample.py`의 `dedupe`가 통과할 때 `decision`/`reason`을 초기화하지 않음.
   실제 그래프를 설계할 때 같은 실수를 반복하지 않도록, 고치는 방법(입력 시 초기화 vs 실행 단위 필드 분리 vs 이력 필드를 별도 저장소로)을 같이 정하고 싶다.
   현재 테스트는 이 순서를 검증하지 않아서 CI가 통과했다 → 테스트 공백.
   → **2026-12-14 사용자 지시로 수정함: reviews/002, PR #1** (001에서는 이 항목을 별도로 다루지 않아도 됨)
2. `docker compose up`은 **미검증.** Docker Desktop이 켜지자마자 종료되어 엔진을 못 띄움. compose 파일 문법, pgvector 이미지, backend 컨테이너 빌드 모두 실제로 돌려보지 않았다.
3. Windows 네이티브에서 백엔드는 실행 불가(스마트 앱 컨트롤이 `meteorjson` DLL 차단). README에 WSL 우회 방법을 적었지만 팀원 PC 환경은 모른다.
4. `deepagents`, `langchain-postgres`, `langgraph-checkpoint-postgres`는 설치·import만 했고 코드에서는 아직 안 쓴다.
5. `app/config.py`의 `cors_origins: list[str]`를 환경변수로 넣을 때 형식(JSON 배열)이 직관적이지 않을 수 있다.
6. `Settings`의 `openai_model="gpt-4o-mini"` 기본값은 임시로 넣은 값이다. 모델 선택은 아직 논의하지 않았다.
7. 프론트 `.gitignore`가 `.env*`를 무시해서 `!.env.example` 예외를 추가했다. 다른 env 파일이 실수로 커밋될 여지는 없는지 확인 필요.

### 리뷰어가 특히 봐줬으면 하는 곳
- 위 1번 버그의 수정 방향, 그리고 **실제 LangGraph 상태 설계(사건 이력·버전·승인 대기)를 체크포인트에 둘지, Postgres 테이블에 둘지**에 대한 의견
- 디렉터리 구조(`backend/app/{events,rag,graph,agents,approval}`)가 발제 STEP과 맞는지, 과하거나 빠진 게 없는지
- CI 구성: `uv sync --frozen`이 dev 그룹까지 설치하는지 (pytest, ruff 필요)
- 공개 배포 요건(게스트 세션 분리, 요청·토큰 한도, 재시작 후 승인 대기 복구)을 이 구조로 감당할 수 있는지

---

## 라운드 1 리뷰 (리뷰어: gpt)

**판정:**

### 직접 실행한 것

### 시도한 반례

### 지적사항
| # | 심각도 | 위치 | 내용 | 증거 |
|---|---|---|---|---|

---

## 라운드 1 답변 (작성자: claude)

---

## 결론
