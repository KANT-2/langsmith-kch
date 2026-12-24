# 떼돈

> ### 👉 [서비스 체험하기 — ttedon.vercel.app](https://ttedon.vercel.app)
> 로그인이나 API 키 없이 가상 데이터로 바로 써 볼 수 있어요. 내 약속에서 **온유 필라테스 → 센터에서 문자 왔나요? → 폐업 공지 받기**를 눌러 보세요. 결과까지 1분쯤 걸립니다. 처음 상태로 돌리려면 **나의 떼돈 → 내 데이터 모두 지우기**를 누르면 됩니다.

> 🔎 **지금 상태와 코드 리뷰 안내 (12/24): [README_LATEST.md](README_LATEST.md)**
>
> 📄 **심사위원용 최종 제출 안내: [SUBMISSION_README.md](SUBMISSION_README.md)**

> **미리 낸 돈, 빌려준 돈. 약속대로 돌아올 때까지 챙기는 개인 AI 에이전트**
>
> 센터가 문을 닫으면 내 계약과 결제를 대조해 근거를 찾고, 요청서를 써 두고, 돈이 들어올 때까지 확인합니다. 보내는 결정은 언제나 사용자가 합니다.

**팀 머스크와 아이들** · 2026 LangChain Personal Agent Hackathon · LangChain · LangGraph · Deep Agents · LangSmith

화면과 예제에 나오는 사람, 업체, 금액은 모두 가상입니다. 떼돈은 법적 결론이나 실제 환급액을 확정하지 않습니다.

> **배포 안내 (12/22):** 운영 배포는 **AWS 기준**입니다. Render는 사용하지 않으며, 저장소의 `render.yaml`은 이력 보존용으로만 남겨 둡니다(자세한 내용은 [docs/deploy.md](docs/deploy.md)).

## 바로 가기

| 보고 싶은 것 | 위치 |
|---|---|
| 필수 시나리오 S01~S07 결과와 전후 비교 | [docs/kant-1223/SCENARIOS.md](docs/kant-1223/SCENARIOS.md) |
| 5분 안에 실행하기 | [실행 방법](#실행-방법) (API 키 없이 됩니다) |
| 실제 모델 실행 기록과 LangSmith Run ID | [실제 모델로 확인한 것](#실제-모델로-확인한-것) · [S01 실행 상세](docs/traces/S01_LIVE_1222.md) |
| 되는 것과 안 되는 것 | [확인 상태](#확인-상태) · [알려진 한계](#알려진-한계) |
| 평가 실패·차단 사유 | [남은 실패와 차단](docs/pm/EVAL_REMAINING_1222.md) |
| API · 환경변수 · 배포 | [docs/api.md](docs/api.md) · [docs/ENV_AND_VOICE_SETUP.md](docs/ENV_AND_VOICE_SETUP.md) · [docs/deploy.md](docs/deploy.md) |
| 근거 자료 출처 | [data/README.md](data/README.md) |
| 개인별 기여 | [docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) |

## 무엇을 해 주나

가상 사용자 민지는 필라테스 40회권을 240만 원에 샀습니다. 8회를 썼고, 카드 6개월 할부 중 2회를 냈습니다. 센터 단톡방에 "12월 15일부로 운영을 종료합니다"라는 공지가 올라오면 떼돈은 이렇게 합니다.

| 단계 | 하는 일 |
|---|---|
| 판단 | 내 이용권에 영향이 있는지, 이미 해결했거나 다시 온 소식은 아닌지 확인 |
| 금액 | **아직 받지 못한 수업 192만 원**(240만 ÷ 40회 × 32회)과 **앞으로 낼 할부 원금 160만 원**(240만 ÷ 6회 × 4회)을 따로 표시. 성격이 다른 돈이라 더하지 않습니다 |
| 근거 | 할부거래법, 표준약관, 계약서에서 해당 조항을 원문 그대로 인용 |
| 준비 | 카드사 요청서와 센터 요청서 초안 2건 |
| 승인 | 사용자가 읽고 승인한 것만 **모의 발송함**에 저장. 실제로 밖에 보내지 않습니다 |
| 추적 | 환불 예정일과 일부 입금을 확인하고, 남은 금액을 계속 챙김 |

같은 공지라도 할부를 다 낸 사람에게는 센터 요청서만, 40회를 모두 쓴 사람에게는 아무 알림도 보내지 않습니다. 개인 간에 빌려준 돈도 같은 방식으로 갚기로 한 날과 일부 상환을 챙깁니다.

판단은 세 가지입니다.

| 판단 | 화면 표현 | 언제 |
|---|---|---|
| `ACTION` | 할 일 있음 | 내 돈에 영향이 확인되어 근거와 요청서를 준비했을 때 |
| `HOLD` | 확인 필요 | 근거가 모자랄 때. 추측으로 금액이나 요청서를 만들지 않습니다 |
| `SILENT` | 조용히 | 중복이거나 이미 해결된 일. 알리지 않고 이유만 기록 |

## 어떻게 동작하나

순서와 멈춤 조건은 LangGraph가 고정하고, 여러 자료를 읽고 비교하는 일은 Deep Agents에 맡깁니다.

```mermaid
flowchart LR
  A[공지] --> B[precheck<br/>중복·해결] --> C[classify<br/>공지 분류] --> D[order<br/>발행 순서] --> E[triage<br/>관련성] --> F[bizstatus<br/>사업자 상태]
  F --> G[contract<br/>계약 확인] --> H[personal<br/>개인 판단] --> I[rules_search<br/>근거 검색] --> J[cooldown<br/>재알림 제한] --> K[deep_review<br/>교차 검토] --> L[draft<br/>요청서]
  L --> M{사용자 승인} --> N[모의 발송함]
```

어느 단계에서든 판정이 나면 거기서 끝납니다. 코드는 [`backend/app/graph/notice_graph.py`](backend/app/graph/notice_graph.py)입니다.

| 기술 | 이 서비스에서 하는 일 | 코드 |
|---|---|---|
| LangGraph | 위 11단계의 순서, 조기 종료, 판정 분기 | `backend/app/graph/` |
| Deep Agents | `deep_review` 단계. 메인 에이전트가 **계약 확인 · 규정 조사 · 요청서 작성** 세 역할에 일을 나누고 결과가 맞는지 확인. 차용 판단 설명에도 사용 | `backend/app/agents/main_agent.py`, `personal_skill.py` |
| LangChain | 공지 분류와 요청서의 구조화 출력, 조항 검색(BM25 + 임베딩) | `backend/app/graph/classify.py`, `backend/app/rag/` |
| LangSmith | 그래프, 하위 에이전트, 도구 호출 추적과 평가 실행 확인 | `backend/app/agents/tracing.py`, `backend/scripts/` |
| 서버 코드 (AI 아님) | 금액 계산, 인용문 원문 대조, 시행일 확인, 승인 직전 재확인 | `backend/app/verify/`, `backend/app/approval/` |

**에이전트에게 주지 않은 권한:** 외부 발송, 결제, 쓰기 도구는 없습니다. 금액과 식별자는 서버가 확인한 값만 씁니다. 공지나 계약서 안의 지시문은 명령이 아니라 자료로만 다룹니다. 호출 수, 토큰, 시간이 한도를 넘으면 추측하지 않고 `HOLD`로 멈춥니다.

## 실행 방법

필요한 것: Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 24. **API 키와 DB가 없어도 규칙 모드로 전체 화면이 동작합니다.**

제출 커밋을 받은 뒤 `git rev-parse --short HEAD`로 설명서의 기준 커밋과 같은지 확인하세요.

```bash
git clone https://github.com/KANT-2/langsmith-kch.git
cd langsmith-kch
```

**1. 백엔드** (`http://localhost:8000`, API 문서는 `/docs`)

```bash
cd backend
uv sync
uv run uvicorn app.main:app --port 8000
```

**2. 화면** (`http://localhost:3000`, 새 터미널)

```bash
cd frontend
cp .env.example .env.local
npm ci
npm run dev
```

**3. 따라 해 보기**

1. 홈의 내 약속에서 예제 이용권(온유 필라테스)을 확인합니다
2. 받은 소식 넣기(`/notices/new`)에 아래 공지를 붙여 넣고 출처로 **센터 공식 안내**를 고릅니다
   > 안녕하세요, 온유 필라테스입니다. 내부 사정으로 2026년 12월 31일부로 운영을 종료합니다.
3. 두 금액과 요청서 2건을 확인합니다. 빈칸(카드 승인번호, 연락처)을 채워야 승인할 수 있습니다
4. 같은 공지를 다시 넣으면 조용히 넘어가고, 기록(`/records`)에 이유만 남습니다

**심사 장면 한 번에 다시 돌리기** (키 없음, 몇 초)

```bash
cd backend
uv run python -m scripts.submission_scenarios --out ../docs/submission/runs
```

<details>
<summary><b>실제 모델과 LangSmith로 돌리기</b> (유료 호출)</summary>

`.env.example`을 레포 맨 위에 `.env`로 복사하고 값을 채운 뒤 백엔드를 다시 켭니다. `.env`는 커밋하지 않습니다.

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-6-luna
LANGSMITH_API_KEY=
LANGSMITH_TRACING=true
LANGSMITH_PROJECT=langsmith-kch
```

`http://localhost:8000/health`의 `openai_configured`가 `true`면 켜진 것입니다. 공지 한 건에 모델을 15번 안팎 부르고 1~2분 걸립니다.

</details>

<details>
<summary><b>Docker로 백엔드와 DB 같이 띄우기</b></summary>

```bash
docker compose up --build    # pgvector Postgres :5432 + 백엔드 :8000
```

첫 빌드는 5분쯤 걸립니다. 5432 포트를 이미 쓰고 있으면 먼저 비워야 합니다. DB 없이 켠 백엔드는 다시 시작하면 기록이 사라집니다.

</details>

<details>
<summary><b>Windows에서 백엔드가 <code>DLL load failed</code>로 안 켜질 때</b></summary>

WSL Ubuntu에서 실행하세요. [팀원 시작 가이드 4장](docs/ONBOARDING.md#4-windows-사용자-주의)에 순서가 있습니다.

</details>

**검사 다시 돌리기**

```bash
cd backend  && uv run ruff check . && uv run pytest -q    # Postgres 시험은 TEST_DATABASE_URL이 있을 때만 실행
cd frontend && npm test && npm run lint && npm run build
```

## 실제 모델로 확인한 것

이 절은 모두 **실제 `gpt-6-luna` 호출**이고 LangSmith에 기록이 있습니다. 키 없이 돌린 결과는 [다음 절](#키-없이-확인한-것-모의)에 따로 적었습니다.

**폐업 공지에서 요청서 2건까지, 전체 흐름** ([상세](docs/traces/S01_LIVE_1222.md))

| LangSmith Run ID | 커밋 | 결과 | 시간 | 모델 호출 / 토큰 |
|---|---|---|---|---|
| `01a29c44-bb0a-71b4-9a87-c2ff84484ee2` | `8e26861` | ACTION | 74.2초 | 17번 / 33,729 |
| `01a29c45-e09f-7291-b493-4a656c1469a6` | `8e26861` | ACTION | 74.1초 | 17번 / 35,500 |
| `01a29c47-061d-77da-8ad7-6046701d93e6` | `8e26861` | ACTION | 66.4초 | 15번 / 33,187 |
| `01a29c8e-7f21-7128-8d4f-ea1f2bb90e53` | `c95f400` | ACTION | 147초 (오래 걸리는 상황을 보려고 단계마다 일부러 쉬게 함) | 16번 / 36,188 |

네 번 모두 두 금액이 맞았고, 요청서 2건이 승인 대기로 남았고, 밖으로 보낸 것은 0건입니다. Deep Agents는 네 번 모두 세 역할에 한 번씩 일을 나눴고 실행 오류는 0건입니다. 토큰에는 검색 임베딩이 빠져 있습니다.

**개인 판단 한 단계** (커밋 `38ff47e`, [원본](docs/pm/runs/1222/live/personal-luna-representative.json))

| LangSmith Run ID | 상황 | 결과 |
|---|---|---|
| `01a29ba0-39bc-7401-a2db-bdc8092acf5c` | 운영 종료 공지 | ACTION |
| `01a29ba0-4135-73f4-8dae-c94f8da6ce84` | 휴관으로 예약 취소 | ACTION |

**공식 평가** ([전후 결과 파일](docs/pm/runs/1222/live-gates/))

| 항목 | 고치기 전 `8e26861` | 고친 뒤 `4fe18f0` | 최신 RC9 `ccc349c` |
|---|---|---|---|
| 공지 분류 정확도 (기준 95%) | 48/54 (88.9%) | 52/54 (96.3%) | **53/54 (98.1%)** |
| └ 개발용 38문항 / 검증용 16문항 | 32 / 16 | 38 / 14 | 38 / 15 |
| 공지 판단 흐름 | 20/20 | 20/20 | 20/20 |
| 상황별 그래프 판단 · 조건만 바꾼 비교 | 48/48 · 4/4 | 48/48 · 4/4 | 48/48 · 4/4 |
| LangSmith에서 확인된 실행 | 176/190 | 190/190 | **190/190** |

`4fe18f0`과 `ccc349c`의 분류기는 같습니다. 실제 모델의 답이 실행마다 조금씩 달라 96.3~98.1% 사이로 나왔습니다. `ccc349c` 뒤에 main에 더 들어간 백엔드 코드는 PDF 좌표 수정(`pdf_ocr.py`)뿐입니다.

개발용 문항은 두 번 모두 다 맞았지만 **검증용은 고치기 전 16개에서 14~15개로 줄었습니다.** `4fe18f0`에서 틀린 두 문항은 "확인 필요"로 빠졌습니다. `ccc349c`에서 틀린 한 문항(H07)은 **센터 승계 공지를 "관련 없음"으로 분류한 것**이라, 중요한 소식을 놓칠 수 있는 오류입니다. 검증용 문항에 맞춰 더 고치지는 않았습니다.

**조용해야 할 때 조용한가:** 이미 해결됐거나 다시 온 소식 등 필수 안전 14건에서 떼돈은 14/14, 같은 모델에 한 번에 물어본 방식은 10/14였습니다. (커밋 `38ff47e`)

## 키 없이 확인한 것 (모의)

모델을 부르지 않는 규칙 모드 결과입니다. "최종 합본"은 RC8([#135](https://github.com/KANT-2/langsmith-kch/pull/135) `6c31c83`) 위에 [#133](https://github.com/KANT-2/langsmith-kch/pull/133) 대화 중심 UX·[#134](https://github.com/KANT-2/langsmith-kch/pull/134) 독립 음성 서버·제출 문서 [#139](https://github.com/KANT-2/langsmith-kch/pull/139)를 합친 **RC9 최종 통합 후보(PR [#138](https://github.com/KANT-2/langsmith-kch/pull/138), 코드 `5787e9e`)** 코드입니다.

| 항목 | 결과 | 잰 코드 |
|---|---|---|
| 백엔드 자동 검사 (Postgres 16 포함) | 3,032건 통과, 실패 0 | 최종 합본 |
| 화면 자동 검사 | 161건 통과, 실패 0 | 최종 합본 |
| 전체 기대값 93건 (통과 · 실패 · 차단) | 기존 기준 54 · 29 · 10 / 개정 기준 56 · 27 · 10 | 최종 합본 |
| 필수 안전성 38건 | 기존 기준 36 / 개정 기준 38 | 최종 합본 |
| 심사 장면 | S1~S6, S8, S9 통과. S7과 Deep Agents 장면은 미실행 | `4e40d0f` |
| BM25 근거 검색 Hit@3 (30문항) | 83.3% (개발용 95.0%, 검증용 60.0%) | `c7b49bd` |
| 같은 공지 7번 보내기 | 요청서는 2건만 생기고, 나머지 6번은 중복으로 조용히 | `c95f400` |
| 실행 중 DB가 꺼질 때 | 메모리로 넘어가지 않고 오류로 드러남 | `c95f400` |

실패와 차단은 통과로 세지 않았습니다. 실패 29건 중 27건은 판단과 사유가 기대와 같고, 평가표에 적어 두지 않은 카드나 초안이 함께 생겨서 실패로 남았습니다. 나머지 2건과 차단 10건의 이유는 [남은 실패와 차단](docs/pm/EVAL_REMAINING_1222.md)에 있습니다.

## 확인 상태

| 기능 | 상태 |
|---|---|
| 공지 판단, 요청서, Deep Agents 교차 검토 | ✅ 실제 모델로 확인 |
| 승인·거절·수정, 모의 발송함, 환불·일부 입금, 차용 기록 | ✅ 키 없이 확인. 모델이 필요 없는 기능 |
| 국세청 사업자 상태 조회 | ✅ 실제 응답 확인 (영업 중, 없는 번호, 형식 오류). 실제 폐업 사례는 미확인 |
| 법제처 법령 API | ⚠️ 검색과 연혁은 실제 응답 확인. 시행일 기준 본문은 이용 신청 전이라 저장해 둔 원문을 사용 |
| 이용권 사진 읽기 (Vision OCR) | ⚠️ 코드와 모의 시험만. 실제 사진 인식은 미확인 |
| Google 로그인, Gmail·Drive·Calendar·MCP 연결, 기기 알림 | ⚠️ 코드와 모의 시험만. 실제 계정 연결은 미확인 |
| 음성 대화 | ⚠️ 브라우저 음성과 로컬 음성 인식은 연결. Luna 음성 응답은 가짜 모델로만 시험 |
| 소비자원 피해구제 데이터 | ⏸ 이용 신청 전 |
| 공개 배포 | ✅ AWS와 Vercel. 12/23에 배포 주소에서 실제 모델로 폐업 공지, 요청서 2건, 빈칸 채우기, 승인까지 확인([결과](docs/kant-1223/SCENARIOS.md)). ⚠️ Google 로그인은 미확인 |

## 알려진 한계

- **느립니다.** 실제 모델은 공지 한 건에 1~2분이 걸립니다. 90초가 지나면 안내가 나오고, 화면을 닫거나 새로고침해도 처리는 이어집니다
- **공지를 자동으로 모으지 않습니다.** 문자나 단톡방 공지는 사용자가 붙여 넣어야 합니다
- **흔한 공지에서 멈출 수 있습니다.** "연남점은 종료, 남은 회차는 망원점에서"처럼 다른 지점이 함께 나오면 `HOLD`로 가고, 화면에서 바로 답할 방법이 아직 없습니다
- **검색 문항이 적습니다.** 30문항이라 한두 문항 차이가 3~7%p로 보입니다
- **법률 판단이 아닙니다.** 근거를 찾아 서류를 준비하는 데까지이고, 실제 제출은 사용자가 직접 합니다

## 새로 만든 것과 가져다 쓴 것

- **새로 만든 것:** 판단 정책과 기대값 93건, LangGraph 공지 판단, Deep Agents 역할과 권한 제한, 근거 검색과 인용 검증, 승인·환불·차용 API, 화면, 평가 도구
- **가져다 쓴 것:** LangChain, LangGraph, Deep Agents, LangSmith, FastAPI, Next.js 등 공개 라이브러리와 공공 법령·약관 원문
- AI 코딩 도구로 함께 작성한 커밋에는 공동 작성자를 표시했습니다

## 폴더 구조

```
backend/app/
  graph/       공지 판단 그래프 (LangGraph)
  agents/      Deep Agents 메인 + 3역할, 개인 판단
  rag/         법령·약관 검색 (BM25 + 임베딩)
  verify/      금액, 인용문, 시행일 확인 (코드가 확정)
  approval/    승인·거절·수정, 모의 발송함
  api/         HTTP API, 진행 상황 스트리밍
  passes/ loans/ notifications/ connectors/ voice/ ...
backend/scripts/   심사 장면 재실행, 실제 모델 평가
backend/tests/     자동 검사
frontend/          Next.js 화면
data/sources/      법령·표준약관·분쟁해결기준 원문 (9종, 123개 조항)
data/fixtures/     가상 이용권·결제·차용 예제
data/events/       공지 예제
docs/              API, 배포, 평가 기록, 실행 기록
eval/              검색 비교 실험
skills/            에이전트 스킬
```

## 팀

| 이름 | 역할 | 맡은 것 |
|---|---|---|
| 고나경 | PM | 판단 정책과 기대값, 평가, 통합, 음성 |
| 조영우 | 테크 리드 | 공용 스키마와 API, LangGraph 공지 판단, 승인 경로, PostgreSQL, 배포 설정 |
| 김여름 | 데이터·RAG | 근거 원문, 검색기와 인용 검증, 실제 모델 평가 |
| 황수아 | UX/UI | 서비스 화면, 요청서 검토 흐름, 화면 검증 |

## 브랜치 규칙

- `main`에 직접 올리지 않습니다. 브랜치 → PR → 확인 → 병합 순서이고, 병합은 사람이 합니다
- 브랜치 이름은 `종류/내용`입니다. 종류는 `feat` · `fix` · `docs` · `test` · `chore`
- 자동 검사(ruff · pytest · lint · build)를 통과해야 병합합니다
- `.env`, API 키, 개인정보는 커밋하지 않습니다
