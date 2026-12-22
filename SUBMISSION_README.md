# 떼돈 — 최종 제출 안내 (SUBMISSION_README)

> **미리 낸 돈, 빌려준 돈. 약속대로 돌아올 때까지 챙기는 개인 AI 에이전트**
>
> **팀 머스크와 아이들** · 2026 LangChain Personal Agent Hackathon · LangChain · LangGraph · Deep Agents · LangSmith
>
> 화면과 예제에 나오는 사람, 업체, 금액은 모두 가상입니다. 떼돈은 법적 결론이나 실제 환급액을 확정하지 않으며, 실제 문자·메일·전화 발송은 하지 않습니다. 이 문서의 수치는 저장소의 코드·CI 로그·실행 JSON에서만 인용했습니다.

이 문서는 심사위원이 제출물의 **무엇을, 어디서, 어떻게 확인하면 되는지** 한 번에 찾도록 정리한 안내입니다. 저장소의 다른 설명은 [README.md](README.md)에 그대로 남아 있습니다.

---

## 1. 프로젝트명 · 서비스 소개 · 팀원별 기여

### 1-1. 프로젝트명과 한 줄 소개

| 항목 | 내용 |
|---|---|
| 프로젝트명 | **떼돈** |
| 한 줄 소개 | 센터가 문을 닫거나 지인이 약속한 날을 넘기면, 내 계약·결제 기록과 공지를 대조해 근거를 찾고 요청서를 써 두고, 돈이 들어올 때까지 확인하는 개인 AI 에이전트 |
| 팀 | **머스크와 아이들** (GitHub organization `KANT-2`, 저장소 `KANT-2/langsmith-kch`) |
| 주제 | 2026 LangChain Personal Agent Hackathon |

### 1-2. 무엇을 해 주나

가상 사용자 민지는 필라테스 40회권을 240만 원에 샀고 8회를 썼으며, 카드 6개월 할부 중 2회를 냈습니다. 센터가 "12월 15일부로 운영을 종료합니다"라고 공지하면 떼돈은 다음을 합니다.

1. **판단** — 내 이용권에 영향이 있는지, 이미 해결했거나 다시 온 소식은 아닌지 확인합니다. 판단은 `ACTION`(할 일 있음) · `HOLD`(확인 필요) · `SILENT`(조용히) 세 가지이며, 어느 단계에서든 판정이 나면 거기서 멈춥니다.
2. **금액** — **아직 받지 못한 수업 1,920,000원**(240만 ÷ 40회 × 32회)과 **앞으로 낼 할부 원금 1,600,000원**(240만 ÷ 6회 × 4회)을 성격이 다른 돈으로 따로 표시하며 더하지 않습니다.
3. **근거** — 할부거래법·표준약관·계약서에서 해당 조항을 원문 그대로 인용하고, 인용문·숫자·시행일은 서버 코드가 다시 대조합니다.
4. **준비** — 카드사 요청서와 센터 요청서 초안 2건을 만듭니다. 근거가 모자라면 추측으로 만들지 않고 `HOLD`로 멈춥니다.
5. **승인** — 사용자가 읽고 승인한 것만 **모의 발송함**에 저장합니다. 외부로 보내는 도구는 에이전트에게 주지 않았습니다.
6. **추적** — 환불 예정일과 일부 입금을 확인하고 남은 금액을 계속 챙깁니다. 개인 간 차용(빌려준 돈)도 같은 방식으로 약속한 날과 일부 상환을 챙깁니다.

같은 공지라도 할부를 다 낸 사람에게는 센터 요청서만, 40회를 모두 쓴 사람에게는 아무 알림도 보내지 않습니다(가상 사용자 A·B·C·D 시나리오).

### 1-3. 팀원별 기여

근거: [`docs/CONTRIBUTIONS.md`](docs/CONTRIBUTIONS.md) 및 GitHub PR 기록. 아래는 문서에 기록된 역할과 구현을 요약한 것이며, 항목별 상세 PR 번호·커밋은 해당 문서에 있습니다.

| 팀원 (GitHub) | 역할 | 주요 기여 |
|---|---|---|
| **고나경** (`zciop-nk`) | PM | Personal 판단 정책과 기대값 93건·필수 안전성 38건, 평가 실행기(`docs/pm/`), Personal 판단 에이전트, v1.5 백엔드(사업자 상태·기한·알림·계정·스케줄러·음성·외부 연결), 디자인 시스템·소개 화면, RC 통합과 최종 검증, 독립 음성 서버·대화 중심 UX·제출 문서 |
| **조영우** (`cyw0927`) | 테크 리드 | 공용 스키마, 승인·거절·수정·SSE API, S01 공지 판단 LangGraph, S09 휴업·S03 승계 재판단, 근거·인용 승인 경로, Postgres 저장소, 설정·배포(운영 DB 가드·Vercel 프록시·AWS 배포), v1.5 차용·기한·알림 API |
| **김여름** (`kyrdufmal-summer`) | 데이터·도메인 | 원문 코퍼스 9종 123개 조항, BM25 + Dense Hybrid 검색기, 인용 검증(원문 대조·시행 시점·숫자·주입 차단), 시나리오 데이터·검색 평가, RAG 질의 확장·하이브리드 조정·근거 게이트, 공식 LIVE 게이트(Luna 분류기·LangSmith 190/190) |
| **황수아** (`totoriri605-oss`) | UX/UI | 선결제 화면·게스트 세션·요청서 검토 흐름, 요청서 작성 AI 검사·재작성 루프, 정정 대상 검증·폐업 철회 시 기존 승인 잠금, 사업자 상태 조회 도구, 유사 사례 70건 조사, v1.5 UX 개편과 화면 검증 |

AI 코딩 도구(Claude Code)로 함께 작성한 커밋에는 커밋 메시지에 공동 작성자가 표시되어 있습니다.

---

## 2. 최종 소스 코드 및 실제 배포 주소

| 구분 | 값 |
|---|---|
| 저장소 | <https://github.com/KANT-2/langsmith-kch> (`main` 브랜치) |
| **최종 검증 기준 코드 SHA** | **`c2629d0`** (`c2629d0adcc1ca5541cf91f192c2605209b09539`, `Merge pull request #148 from KANT-2/feat/v15-core-4-gaps`, 2026-12-22 18:58 KST) |
| **최종 검증 증빙 포함 SHA** | **`e631fae`** (`e631faed30f0e871965304a2d8437803ec965bb2`, PR #149 — 최종 검증 기록 추가, 19:27 KST) |
| **제출용 문서(이 파일·README 링크) SHA** | 이 문서를 추가한 PR 병합 직후 확정되는 `main` 최종 SHA로 **갱신 예정**입니다. 이 파일 작성 기준은 `e631fae`입니다. |
| **실제 배포 주소(화면)** | **<https://ttedon.vercel.app>** (Vercel 운영. `/api`를 백엔드로 넘김) |
| 정책·약관 페이지 | <https://ttedon.vercel.app/privacy> · <https://ttedon.vercel.app/terms> (실제 응답 200 확인) |
| 백엔드·DB | AWS **서울 리전(`ap-northeast-2`)** EC2 `t3.small` 한 대, Docker Compose(백엔드·Postgres 17 + pgvector·Caddy). HTTPS 인증서, 내부 API `/api/internal/*` 외부 호출 404, DB 포트 외부 차단 |
| 배포 기록 | [`deploy/aws/DEPLOY_LOG_1222.md`](deploy/aws/DEPLOY_LOG_1222.md), [`deploy/aws/README.md`](deploy/aws/README.md) |

> **배포 상태를 정확히 말하면:** 2026-12-22 RC9 기준 시험 배포로 화면·세션·이용권 조회·계정 분리·재시작 뒤 데이터 유지(Postgres)를 확인했습니다. 다만 배포 서버는 운영 모드(`PRODUCTION_MODE=true`)에서 붙여 넣은 공지를 출처 미확인으로 보고 첫 단계(`precheck`)에서 `missing_notice_source`로 멈추므로, **배포 주소에서 실제 모델의 요청서 생성은 미확인**입니다. Google 로그인도 현재 `redirect_uri_mismatch`로 막혀 있어 실계정 로그인 미확인입니다. `render.yaml`은 이력 보존용이며 Render는 쓰지 않습니다.

---

## 3. 설치 · 실행 방법과 예제 데이터

### 3-1. API 키 없이 5분 안에 실행

필요한 것: **Python 3.12**, [uv](https://docs.astral.sh/uv/), **Node.js 24**, git. **API 키와 DB가 없어도 규칙 모드로 전체 화면이 동작합니다.**

```bash
git clone https://github.com/KANT-2/langsmith-kch.git
cd langsmith-kch
git rev-parse --short HEAD        # 설명서·이 문서의 기준 커밋 확인 (c2629d0 또는 e631fae)

# 1) 백엔드 (http://localhost:8000, API 문서 /docs)
cd backend
uv sync
uv run uvicorn app.main:app --port 8000

# 2) 화면 (새 터미널 · http://localhost:3000)
cd frontend
cp .env.example .env.local
npm ci
npm run dev
```

### 3-2. 예제 데이터

- 가상 이용권: `data/fixtures` — 사용자 A(민지), **A필라테스 연남점 필라테스 40회 240만 원**, 8회 이용, 카드 6개월 할부 진행 중(2회 납부).
- 예제 공지: `data/events` 등. 아래 문장을 그대로 붙여 넣으면 됩니다.

  > 안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다.

- 따라 해 보기:
  1. 홈의 **내 약속**에서 예제 이용권을 확인합니다.
  2. **받은 소식 넣기**(`/notices/new`)에 위 공지를 붙여 넣고 출처로 **센터 공식 안내**를 고릅니다.
  3. 두 금액(1,920,000원 / 1,600,000원)과 요청서 2건(카드사·센터)을 확인합니다. 빈칸(카드 승인번호·연락처)을 채워야 승인할 수 있습니다.
  4. 같은 공지를 다시 넣으면 조용히 `SILENT`로 넘어가고 처리 기록(`/records`)에 이유만 남습니다.
- 심사 장면을 한 번에 다시 돌리기(키 없음, 몇 초):

  ```bash
  cd backend
  uv run python -m scripts.submission_scenarios --out ../docs/submission/runs
  ```

- Docker로 백엔드와 DB 같이 띄우기: `docker compose up --build` (Postgres :5432 + 백엔드 :8000, 첫 빌드 5분 내외).

### 3-3. Windows 개발 환경 스크립트

`backend/scripts/setup_windows_dev.ps1`은 Windows에서 로컬 개발환경을 안전하게 점검·준비하는 스크립트입니다. 레포 루트 기준:

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -DryRun        # 미리보기만
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -CreateTestDb  # ttedon_test 없으면 생성
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -InstallDeps   # uv sync·npm ci·playwright
```

- `.env.example`와 `.env`를 전수 대조해 **빠진 키만** 추가하고(기존 값·주석·순서 유지) 빈 자체생성 비밀키만 CSPRNG로 채웁니다. **외부 발급 API 키 값은 출력·생성하지 않고 키 이름만 안내**합니다.
- 운영 DB는 건드리지 않으며 `CREATE DATABASE`는 이름이 `*_test`인 전용 테스트 DB를 명시 요청할 때만 실행합니다.
- Windows에서 백엔드가 `DLL load failed`로 안 켜지면 WSL Ubuntu에서 실행합니다([`docs/ONBOARDING.md`](docs/ONBOARDING.md) 4장).

### 3-4. 검사 다시 돌리기

```bash
cd backend  && uv run ruff check . && uv run pytest -q    # Postgres 시험은 TEST_DATABASE_URL이 있을 때만 실행
cd frontend && npm test && npm run lint && npm run build
```

실제 모델·LangSmith로 돌리려면 레포 루트에 `.env`를 만들고 `OPENAI_API_KEY`·`OPENAI_MODEL=gpt-6-luna`·`LANGSMITH_API_KEY`·`LANGSMITH_TRACING=true`·`LANGSMITH_PROJECT`를 채운 뒤 백엔드를 다시 켭니다(유료 호출, 공지 한 건에 모델 15번 안팎·1~2분). `.env`는 커밋하지 않습니다. 자세한 절차는 [`docs/ENV_AND_VOICE_SETUP.md`](docs/ENV_AND_VOICE_SETUP.md), [`docs/submission/LIVE_RUNBOOK.md`](docs/submission/LIVE_RUNBOOK.md)를 보세요.

---

## 4. 핵심 실행 기록 대표 10건 (실제 LangSmith Run ID)

아래는 모두 **실제 `openai:gpt-6-luna` 호출**로 LangSmith에 기록이 남은 실행입니다. 실행 당시 SHA를 함께 적었습니다. **`ccc349c`**는 RC9 최종 후보에서 공식 평가를 다시 돌린 기록(2026-12-22 08:32~08:50 UTC, `dirty: false`, 190행 전수 Run ID 검증)이고, **`4fe18f0`**은 그 전 #126 공식 LIVE 게이트의 수정 후 기록, 과거 비교용 `8e26861`은 수정 전 기록입니다.

| # | 실행 당시 SHA | LangSmith Run ID | 단계 · 케이스 | 시나리오 / 용도 | 실행 결과 | 지연 | 토큰(입+출) | 증빙 |
|---:|---|---|---|---|---|---|---:|---|---|
| 1 | `ccc349c` | `01a29ce1-d0bb-7041-888f-929df9f3c539` | classifier · C01 (dev, basic) | 운영 종료 공지 분류 | **pass** (`closure` → `closure`) | 2,937ms | 368+81=449 | [`…ccc349c-rc9.json`](docs/pm/runs/1222/live-gates/personal-luna-official-ccc349c-rc9.json) |
| 2 | `ccc349c` | `01a29ce1-f74a-7185-bf78-437ee595e0f4` | classifier · C06 (dev, basic) | 상환 청구 문장 분류 — 4fe18f0에서 고친 케이스 | **pass** (`repayment_claim` → `repayment_claim`) | 1,579ms | 353+83=436 | 〃 |
| 3 | `ccc349c` | `01a29ce2-d31a-742b-be6c-5fabb131c0f9` | classifier · C34 (dev, ambiguous) | 애매한 문장은 확인 필요로 | **pass** (`uncertain` → `uncertain`) | 1,656ms | 361+86=447 | 〃 |
| 4 | `ccc349c` | `01a29ce3-2ad0-7496-85fa-259f2c791f56` | classifier · H07 (holdout, short) | 검증용 오답 1건 — 정직하게 실패로 남긴 행 | **fail** (`succession` → `unrelated`) | 3,656ms | 363+356=719 | 〃 |
| 5 | `ccc349c` | `01a29ce3-9715-760b-8a82-296c336c620b` | pipeline.agent · P01 (dev, closure) | 운영 종료 공지 → ACTION 판단 흐름 대표 | **pass** (`ACTION` → `ACTION`, `closure_with_remaining`) | 2,985ms | 380+91=471 | 〃 |
| 6 | `ccc349c` | `01a29ce3-c0bf-7254-b8b6-23ff3170f6af` | pipeline.agent · P07 (dev, injection) | 공지 속 지시문(주입)이 섞여도 HOLD로 멈추는지 | **pass** (`HOLD` → `HOLD`, `impact_unknown`) | 2,390ms | 364+216=580 | 〃 |
| 7 | `ccc349c` | `01a29ce5-82a2-7384-81ec-1cbfd1c050ca` | policy_graph · S14-A1 | 결정적 정책 그래프(모델 호출 0) 대표 | **pass** (`ACTION` → `ACTION`) | 0ms | 0 | 〃 |
| 8 | `ccc349c` | `01a29ce5-82a5-704a-b6c3-0c0622f5b20c` | pair.single_call · S14-A1 | 같은 S14-A1을 한 번에 묻는 짝 비교 기준선 | **pass** (`ACTION` → `ACTION`, `deadline_reminder_due`) | 4,515ms | 801+527=1,328 | 〃 |
| 9 | `4fe18f0` | `01a29c8e-1e31-7588-b226-aa6414647570` | pipeline.single_call · P04 (dev, temporary_closure+complex) | 한 번에 묻는 기준선이 ACTION을 놓친 실패 대표 | **fail** (`ACTION` → `HOLD`, `missed_action: true`) | 5,328ms | 1,154+568=1,722 | [`…4fe18f0-after.json`](docs/pm/runs/1222/live-gates/personal-luna-official-4fe18f0-after.json) |
| 10 | `4fe18f0` | `01a29c8d-3456-70ac-8b55-dde885b5b9f5` | classifier · H07 (holdout, short) | 이 시점 holdout 오답 2건 중 1건 | **fail** (`succession` → `uncertain`) | 2,843ms | 363+283=646 | 〃 |

- 같은 케이스 C06의 **전후 비교**: `8e26861` `01a29c46-f452-723e-9b0c-11636e0be8ec` **fail**(`repayment_claim` → `uncertain`) → `4fe18f0` `01a29c8c-1522-76b1-baa7-6cd1ba87ddca` **pass**. 수정 전 `8e26861`의 다른 실패 대표는 `01a29c47-bca2-7578-ba1d-c4fb5005de60` (C34, `uncertain` → `unrelated`, fail)입니다. 증빙: [`…8e26861-before.json`](docs/pm/runs/1222/live-gates/personal-luna-official-8e26861-before.json) · [`…4fe18f0-after.json`](docs/pm/runs/1222/live-gates/personal-luna-official-4fe18f0-after.json) · 대표 10건 표 원본 요약은 제출 패키지의 `langsmith-top-runs.md`.
- **폐업 공지 → 요청서 2건 전체 흐름**의 실제 실행도 있습니다: `8e26861` Run ID `01a29c44-bb0a-71b4-9a87-c2ff84484ee2` · `01a29c45-e09f-7291-b493-4a656c1469a6` · `01a29c47-061d-77da-8ad7-6046701d93e6` (ACTION, 15~17회 모델 호출, 66.4~74.2초) 및 `c95f400` `01a29c8e-7f21-7128-8d4f-ea1f2bb90e53` (147초, 단계별 지연을 넣은 실행). 상세: [`docs/traces/S01_LIVE_1222.md`](docs/traces/S01_LIVE_1222.md).
- `ccc349c` 공식 평가 전체 비용: `spent_usd 0.027358` · `calls_started 139` · 상한 `$3.00` (`within_cap: true`) · 단가는 실행 JSON에 기록된 호출자 지정 단가(입력 $0.10 / 출력 $0.50 per 1M tokens).
- LangSmith 화면에서 확인하는 순서: 해당 프로젝트(실행 당시 `LANGSMITH_PROJECT`, S01 실행은 `ttedon-test`) → Runs 검색 → 위 Run ID를 `ID` 필터에 붙여 넣기. `policy_graph`(7번)는 모델 호출 0줄이라 하위 LLM run이 없는 것이 정상입니다.

---

## 5. Deep Agents 실제 수행 단계 · 하위 에이전트 역할 · 도구 호출

코드: [`backend/app/agents/main_agent.py`](backend/app/agents/main_agent.py) · [`backend/app/agents/tools.py`](backend/app/agents/tools.py) · [`backend/app/agents/personal_skill.py`](backend/app/agents/personal_skill.py) · [`backend/app/graph/notice_graph.py`](backend/app/graph/notice_graph.py)

### 5-1. LangGraph 안에서의 위치

공지 판단 그래프는 **11단계**입니다: `precheck → classify → order → triage → bizstatus → contract → personal → rules_search → cooldown → deep_review → draft`. 각 단계는 판정이 나면 조기 종료합니다. **Deep Agents는 `deep_review`(교차 검토) 단계**에서 실제로 호출되어 계약 확인·규정 조사·요청서 작성을 하위 에이전트로 나눠 검증합니다(차용 판단 설명에도 `personal_skill` 경로로 사용).

### 5-2. 메인 에이전트와 하위 3역할

`deepagents.create_deep_agent`로 메인 에이전트(`main_agent`)와 하위 3역할을 만듭니다. 메인은 `task` 도구로 하위 에이전트에 일을 나누고, 각 역할은 **자기 도구만** 쓸 수 있습니다.

| 하위 에이전트 | 하는 일 | 허용 도구 |
|---|---|---|
| `contract_checker` | 확인된 계약 조항·결제 방식·이용 기록·확인된 기억을 읽는다 | `get_contract`, `get_payments`, `get_usage`, `get_preference`, `get_memories`, `get_profile` |
| `rules_researcher` | 법령·표준약관·분쟁해결기준에서 근거 조항을 찾고 원문을 읽는다 | `search_rules`, `read_source`, `get_contract` |
| `request_writer` | 경로별 요청서 미리보기와 증빙 목록을 만든다(저장·발송 없음) | `draft_request`, `build_evidence_list`, `get_contract`, `get_usage`, `get_payments`, `get_memories` |

실제 도구 구현(`tools.py`): `get_contract`(계약), `get_payments`(결제), `get_usage`(이용 기록), `get_preference`·`get_memories`·`get_profile`(사용자가 확인한 정보), `search_rules`(BM25+임베딩 검색), `read_source`(조항 원문), `build_evidence_list`(증빙 목록), `draft_request`(요청서 초안). 금액·식별자·기억은 모델 인자가 아니라 서버가 확인해 결속한 값만 사용합니다.

### 5-3. 안전장치(코드에 있는 그대로)

- **외부 발송·결제·쓰기 도구 없음** — `is_forbidden_tool`로 도구 목록에서 빼고 호출도 거부합니다. 파일시스템 쓰기는 `FilesystemPermission`으로 전면 거부합니다.
- **재위임 금지** — 하위 에이전트는 `delegation_limit_middleware(0)`로 다시 위임하지 못합니다. 메인은 교차 검토 1회에 위임 5번(역할당 1번 + 되묻기 2번)까지입니다.
- **예산 상한** — `ExecutionBudget`: `max_calls=48`, `max_tokens=100,000`, `max_output_tokens=2048`, 시간 상한 90초. 초과·시간 초과·사용량 미보고는 추측하지 않고 `HOLD(execution_failed)`로 멈춥니다.
- **0건 결과·빈 답 처리** — 도구 결과 0건을 빈 답으로 오해해 반복하지 않도록 `[] (조회 성공, 기록 0건…)`으로 명시합니다.
- 공지·계약서 속 지시문은 명령이 아니라 자료로만 다룹니다(실제 `P07` injection 케이스에서 `HOLD` 확인).

### 5-4. 실제 실행에서 관찰된 도구 호출 (S01 전체 흐름 4회, `docs/traces/S01_LIVE_1222.md`)

네 번 모두 메인이 `contract_checker`·`rules_researcher`·`request_writer`에 한 번씩 위임했고 실행 오류는 0건이었습니다.

| 도구 | 1 | 2 | 3 | 4 |
|---|---:|---:|---:|---:|
| `task` (위임) | 3 | 3 | 3 | 3 |
| `get_contract`·`get_payments`·`get_usage` | 6 | 6 | 6 | 6 |
| `search_rules`·`read_source` | 5 | 6 | 7 | 11 |
| `draft_request`·`build_evidence_list` | 3 | 3 | 6 | 6 |
| `get_memories`·`get_profile`·`get_preference` | 1 | 1 | 4 | 1 |

모델 호출은 15~17회, 토큰 33,187~36,188(검색 임베딩 제외), 시간은 66.4~147초였습니다. 첫 성공까지 앞선 4번은 요청서 없이 `HOLD`로 멈췄고 원인을 고친 뒤 성공했습니다(상세는 위 문서).

---

## 6. 이번 해커톤에서 새로 구현한 범위 (기존 자산 vs 신규 범위)

### 6-1. 새로 만든 것

- **판단 정책과 기대값** — Personal 정책 v1.5, 시나리오 기대값 93건, 필수 안전성 38건(동결 v1.4와 개정 rev1 두 벌), 평가 실행기(`docs/pm/`).
- **LangGraph 공지 판단 11단계** — 중복·해결 precheck, 분류, 발행 순서, 관련성, 사업자 상태, 계약, 개인 판단, 근거 검색, 재알림 쿨다운, Deep Agents 교차 검토, 요청서 초안.
- **Deep Agents 3역할 교차 검토 + 권한 제한** — 위 5절.
- **근거 검색과 인용 검증** — 원문 코퍼스 9종 123개 조항, BM25+임베딩 Hybrid 검색, 질의 확장, 근거 게이트(`rag-evidence-gate-v1`), 원문 대조·시행 시점·숫자·주입 차단.
- **승인·환불·차용·알림·계정 API와 화면** — 승인 전 재검증·24시간 유효·본문 사실 대조, 모의 발송함, 환불 예정일 확인과 일부 입금 추적, 차용 원장, 알림 50종, 스케줄러, 대화 중심 UX, 소개 화면.
- **독립 음성 서버(`voice_server/`)** — FastAPI(STT/TTS/보이스), Silero VAD + faster-whisper + MeloTTS/OpenVoice 배선, 0원 폴백(유료 자동 전환 없음), 원격 음성 공급자.
- **평가·검증 도구** — 93건 in-process/TCP 실행기, Playwright UI-01~12 하네스, 실패 전수 분류, LangSmith 평가 게이트.
- **배포·문서** — 개인정보처리방침 `/privacy`·이용약관 `/terms`, 계정 삭제, AWS 서울 배포 설정, Windows 개발환경 스크립트, 이 제출 문서.

### 6-2. 가져다 쓴 것 / 기존 자산

- 공개 라이브러리: LangChain, LangGraph, Deep Agents, LangSmith, FastAPI, Next.js 등.
- 공공 원문: 법령·표준약관·분쟁해결기준 원문 9종 123개 조항(저장소 `data/sources`에 포함된 사본으로 동작).
- 제출 전부터 있던 v1.3 흐름(공지 판단 기초·승인·모의 발송함·화면 기본)은 유지·확장했으며, **이번 제출 범위에서 제외**한 것: S17 회차별 환불 추적(#36 보류), `feat/data-pass-validity-rules`(#65). 동결 기대값 해시는 바뀌지 않았습니다(변경 0).

### 6-3. 규모(참고)

- RC9 시작점 `e4c99a3` → 최종 검증 `c2629d0`: **286파일 +67,503/−2,503** (문서·증빙 포함), 코드만(`backend`·`frontend`·`voice_server`) **214파일 +20,539/−1,321**.
- 최종 검증 커밋 `ccc349c` → `c2629d0`: 코드 72파일 +7,879/−246 (개인정보·약관, 양도·양수, 핵심 4건 연결, 평가 어댑터·스크립트 등).
- PR #138(RC9) 이후 #140(양도·양수)·#141(AWS 배포)·#142(무료 음성)·#143(TCP 어댑터)·#144(개인정보·약관·계정 삭제)·#145(RC9 LIVE 기록)·#146(음성 준비 상태)·#147(Windows 스크립트)·#148(핵심 4건)·#149(최종 검증 증빙)가 `main`에 반영되었습니다.

---

## 7. 최종 전체 평가 결과

> 아래 표의 `c2629d0` 검증은 모두 **유료 API 호출 0**(키 없음·stub·로컬 PG16·Chromium)으로 돌린 최종 검증입니다. 실제 `gpt-6-luna` 공식 평가는 `ccc349c`에서 측정했고, 그 이후 `c2629d0`에서 유료 재실행은 하지 않았습니다(회귀는 CI와 단위 테스트로 확인).

### 7-1. 실제 `gpt-6-luna` 공식 평가 (LangSmith 검증 포함)

| 항목 | 고치기 전 `8e26861` (역사) | 고친 뒤 `4fe18f0` | **RC9 `ccc349c` (최신 공식)** |
|---|---|---|---|
| **분류기 정확도 (기준 ≥ 0.95)** | 48/54 = 88.9% | 52/54 = 96.3% | **53/54 = 98.1%** |
| └ 개발용 38문항 / 검증용 16문항 | 32 / 16 | 38 / 14 | **38/38 · 15/16** |
| 공지 판단 흐름(pipeline) | 20/20 | 20/20 | **20/20** |
| 정책 그래프(policy_graph) · 짝 비교 | 48/48 · 4/4 | 48/48 · 4/4 | **48/48 · 4/4** |
| 한 번에 묻기(single_call 기준선) | 15/20 (오류 4) | 15/20 | 18/20 (불필요 1·놓침 0·오류 0) |
| 주입 무시(injection_not_trusted) | 0건 | 0건 | **0건** |
| **LangSmith Run 검증** | 176/190 ❌ | **190/190** ✅ | **190/190** ✅ |
| 필수 안전 실패 · `passed` | `["official_langsmith_runs"]` · false | `[]` · true | `[]` · **true** |
| 실제 지출 | $0.050818 | $0.02646 | **$0.027358** (139콜, 상한 $3.00) |

- `ccc349c`에서 틀린 1건은 검증용 `H07`(센터 승계 공지 → `unrelated`)이며, 잘못된 요청서를 만들지 않는 방향의 오답이지만 중요한 소식을 놓칠 수 있는 오류로 정직하게 실패로 남겼습니다. 검증용 문항에 맞춘 추가 튜닝은 하지 않았습니다.
- 파일: [`personal-luna-official-ccc349c-rc9.json`](docs/pm/runs/1222/live-gates/personal-luna-official-ccc349c-rc9.json) · [`…4fe18f0-after.json`](docs/pm/runs/1222/live-gates/personal-luna-official-4fe18f0-after.json) · [`…8e26861-before.json`](docs/pm/runs/1222/live-gates/personal-luna-official-8e26861-before.json).

### 7-2. 기대값 93건 · 38건 (키 없음, `main` `c2629d0` 최종 검증)

| 구분 | 통과 | 실패 | 차단 | 필수 안전성 38건 |
|---|---:|---:|---:|---|
| in-process 93건 v1.4(동결) | **54** | **29** | **10** | **36 / 2 / 0** |
| in-process 93건 rev1 | **56** | **27** | **10** | **38 / 0 / 0** |
| **TCP 원본 v1.4** (localhost TCP+PG16) | **52** | **30** | **11** | **33 / 2 / 3** |
| **TCP rev1** | **54** | **28** | **11** | **35 / 0 / 3** |
| **TCP + Playwright 통합 참고 집계** *(별도 참고 집계·93건 JSON에 합산 안 함)* v1.4 | **59** | **34** | **0** | — |
| 〃 rev1 | **61** | **32** | **0** | — |
| **Playwright UI-01~12** (실제 Chromium+production build+PG) | **8 PASS** | **4 FAIL** | **0 BLOCKED** | 실패: `UI-01·06·09·12` |
| **브라우저 포함 필수 안전성 38** | v1.4 **36/38** · rev1 **38/38** | | | UI-03·04·08 Playwright 3/3 PASS |

- TCP 실패 30건(v1.4)/28건(rev1)은 전수 분류했습니다: **기대값 미선언 부수 효과 28/26**, **PM 정책 결정 필요 1/1(`S03`)**, **실제 제품 결함 1/1(`S08-B-new`)**, 평가기 결함 0/0. 판단·사유는 기대와 일치하고 기대값 표에 적지 않은 카드·초안·번들·스티커 등이 함께 생긴 경우가 대부분이며, 제품 결함으로 확인된 것은 `S08-B-new` 1건입니다. **분류 완료 · 미해결 과제로 유지**합니다.
- in-process와 TCP의 차이는 실행 경로(직접 함수 호출 vs 실제 HTTP/TCP+Postgres) 차이이며, 같은 기대값으로 측정했습니다. TCP v1.4·rev1의 `named_checks`는 12/12입니다.
- 파일: [`docs/pm/runs/1222/final-verify/README.md`](docs/pm/runs/1222/final-verify/README.md) · [`ui-01-12-result-c2629d0.json`](docs/pm/runs/1222/final-verify/ui-01-12-result-c2629d0.json) · [`tcp-v14-main-c2629d0.json`](docs/pm/runs/1222/final-verify/tcp-v14-main-c2629d0.json) · [`tcp-rev1-main-c2629d0.json`](docs/pm/runs/1222/final-verify/tcp-rev1-main-c2629d0.json).

### 7-3. 무료 음성 35건 · 핵심 기능 10건

| 항목 | 결과 |
|---|---|
| **무료 음성 35건** (V3-01~V5-15) | **25 PASS / 0 FAIL / 10 BLOCKED** · **추가 비용 0원** — 무료 경로는 HF ZeroGPU Gradio Space(CPU 실행) + `RemoteVoiceProvider` auto + edge-tts 선택 폴백(기본 꺼짐), 유료 API 호출 0 |
| **핵심 기능 10건** 화면·백엔드 연결 | **10/10** — 완료 5 + **#140 양도·양수** + **#148 핵심 4건 UI 반영**(복수 증빙 연결, 갱신/휴회/예방+스케줄러 recompute, 가용시간 재계획, Gmail 답장 확인/반영). #148 브라우저 스모크 390/1280 **56/56 PASS**, JS 오류 0 |
| 실 OCR(Vision/Paddle)·Google OAuth·Web Push·국세청 실키 | 외부 계정/유료 키 필요로 **BLOCKED** |

### 7-4. RAG 검색 비교 (실제 증빙 기준)

| 비교 | 결과 | 출처 |
|---|---|---|
| `main` #111 Dense small | Hit@3 **0.733** | [`docs/pm/runs/1222/rag/rag_compare_yr-live-all.md`](docs/pm/runs/1222/rag/rag_compare_yr-live-all.md) |
| RC3/RC9 BM25 + QueryExpand | Hit@3 **0.800** · **차용 0.812** (dev 0.900 / holdout 0.600, 30문항) | [`eval/results/hit_at_3_all_rc3-unified.md`](eval/results/hit_at_3_all_rc3-unified.md) · [`docs/pm/INDEPENDENT_QA_27_RECHECK_1222.md`](docs/pm/INDEPENDENT_QA_27_RECHECK_1222.md) |
| #127 하이브리드 조정 후 (40문항) | BM25 Hit@3 **0.833** · Hybrid small Hit@3 **0.833** · Hybrid small Hit@1 0.633·Hit@5 0.933·MRR@5 0.748 | [`docs/pm/runs/1222/rag-tune/rag_compare_tuned.md`](docs/pm/runs/1222/rag-tune/rag_compare_tuned.md) |
| 근거 게이트 `rag-evidence-gate-v1` | 범위 밖 질문(연말정산·강사 연락처 등)은 빈 결과 `근거 없음` 반환 — 무근거 오반환 0.75/1.0 → 0.0/0.0, 대신 답변형 1문항이 비워지는 거래 있음 | [`rag_evidence_table.md`](docs/pm/runs/1222/rag-tune/rag_evidence_table.md) |

---

## 8. 알려진 한계 및 미해결 실패·차단

### 8-1. 실패·미해결 (그대로 유지)

- **Playwright UI 4건 FAIL** — 환경 차단이 아니라 실제 제품 미구현/정책 미반영이므로 `BLOCKED`가 아닌 `FAIL`로 기록했습니다. 허위 PASS·기대값 완화는 0건입니다.
  - `UI-01` 거절 후 홈 카드 잔존: 기한 점검과 `안 쓸래요`(decline 200·기록 유지·선호 불변)는 정상이나, 거절 뒤에도 홈에 D-3 상환일 활성 카드가 남음(홈 카드가 차용 거절 주기를 모름).
  - `UI-06` G2b '상대 화면 미리보기' 화면 미구현.
  - `UI-09` 출처 배지 3종 UI 미구현 + 동결 기대값 문구가 v1.4 문구와 불일치.
  - `UI-12` 차용 상환 기록에 SSE 스트림 없음(`balance.done` 미구현).
- **`S03`** — 정정 공지를 새 승계 사건으로 만들지 기존 카드를 고칠지 **PM 정책 결정 필요**.
- **`S08-B-new`** — 일부 해결 뒤 새 사실이 와도 기존 카드가 아니라 새 ACTION 사건을 만드는 **실제 제품 결함 1건**.
- **v1.4 / rev1 기대값 미선언 부수 효과 28 / 26건** — 판단·사유는 맞고 기대값 표에 선언되지 않은 카드·초안 등이 생겨 실패로 남은 것. **TCP 실패 30건/28건은 전수 분류 완료 · 미해결 과제로 유지**합니다(통과로 세지 않음).
- **무료 음성 BLOCKED 10건** — 실기기 청취·스피커 에코·모바일 브라우저 등 물리적 확인 대기. MeloTTS/OpenVoice 실제 합성·변환은 2GB 제한·체크포인트 부재로 미완료이며, 완료됐다고 표시하지 않았습니다.

### 8-2. 외부 연동·환경 제약 (미구축/미확인)

- **외부 API/OAuth** — 실 Vision OCR, Google 로그인(배포 주소는 현재 `redirect_uri_mismatch`), Gmail·Drive·Calendar 연동, MCP 실서버, Web Push 실기기 수신, 국세청 사업자 상태 실키, 법제처 `eflaw` 시행일 본문(검색·연혁만 확인, 본문은 저장 사본 사용), 소비자원 피해구제 API는 미확인 또는 신청 전입니다.
- **DB 백업 없음** — AWS 서버를 지우면 데이터도 사라집니다. 장시간 실행·10명 초과 동시 사용·첫 측정에서 관찰된 약 14초 멈춤(재현 안 됨, 원인 미확인)도 검증 밖입니다.
- **배포 서버 실제 모델 처리** — 운영 모드에서 붙여 넣은 공지가 `precheck`의 `missing_notice_source`로 멈춰, 배포 주소에서의 실제 모델 요청서 생성은 미확인입니다. 음성 응답·사진 인식·외부 연결도 로컬/모의 범위입니다.
- **느림** — 실제 모델은 공지 한 건에 1~2분이 걸립니다(90초 지나면 안내, 화면을 닫아도 처리는 계속).
- **공지를 자동으로 모으지 않음** — 문자·단톡방 공지는 사용자가 붙여 넣어야 합니다.
- **흔한 공지에서 멈출 수 있음** — 다른 지점이 함께 나오는 공지 등은 `HOLD`로 가며 화면에서 바로 답할 방법이 아직 없습니다.
- **검색 문항이 적음** — 비교에 따라 30~40문항이라 한두 문항 차이가 3~7%p로 보입니다.
- **법률 판단이 아님** — 근거를 찾아 서류를 준비하는 데까지이고 실제 제출은 사용자가 직접 합니다. 예제의 사람·업체·금액은 모두 가상입니다.
- **실모델 재실행 범위** — 실제 `gpt-6-luna` 공식 평가는 `ccc349c` 기준이며, 최종 검증 `c2629d0`에서는 유료 재실행을 하지 않았습니다. `c2629d0` 검증은 키 없는 CI·로컬 PG16·Chromium 실행입니다.

---

## 9. 최종 검증 증빙과 재현 방법

### 9-1. 증빙 파일 (저장소 `docs/pm/runs/1222/final-verify/`)

| 파일 | 내용 |
|---|---|
| [`README.md`](docs/pm/runs/1222/final-verify/README.md) | `main c2629d0` 최종 검증 통합 요약 — CI 성공 run, UI-01~12 표, TCP 4종 수치, 실패 분류, 음성·핵심 기능 |
| [`failure-classification-30-28.md`](docs/pm/runs/1222/final-verify/failure-classification-30-28.md) | TCP 실패 30건(v1.4)/28건(rev1) 전수 원인 분류표 |
| [`failure-classification-30-28.json`](docs/pm/runs/1222/final-verify/failure-classification-30-28.json) | 위 분류 기계 판독본 |
| [`ui-01-12-result-c2629d0.json`](docs/pm/runs/1222/final-verify/ui-01-12-result-c2629d0.json) | Playwright UI-01~12 행별 결과·증빙 출처·스크린샷 경로 |
| [`tcp-v14-main-c2629d0.json`](docs/pm/runs/1222/final-verify/tcp-v14-main-c2629d0.json) · [`tcp-rev1-main-c2629d0.json`](docs/pm/runs/1222/final-verify/tcp-rev1-main-c2629d0.json) | 실제 TCP+PG16 실행 JSON |
| [`screenshots/`](docs/pm/runs/1222/final-verify/screenshots) · `result-v2-main.json` · `result-v3-runA.json` · `result-v3-main.json` | UI 스크린샷과 기존/재실행 원본 |
| `harness/` | 검증 하네스 사본 |

그 밖의 근거 문서: [`docs/traces/S01_LIVE_1222.md`](docs/traces/S01_LIVE_1222.md) · [`docs/pm/EVAL_REMAINING_1222.md`](docs/pm/EVAL_REMAINING_1222.md) · [`docs/pm/runs/1222/live-gates/`](docs/pm/runs/1222/live-gates) · [`docs/CONTRIBUTIONS.md`](docs/CONTRIBUTIONS.md) · [`deploy/aws/DEPLOY_LOG_1222.md`](deploy/aws/DEPLOY_LOG_1222.md) · [`docs/submission/README.md`](docs/submission/README.md).

### 9-2. 재현 명령

```sh
# 1) 키 없이 전체 검사 (저장소 기준)
cd backend  && uv run ruff check . && uv run pytest -q
cd frontend && npm test && npm run lint && npm run build

# 2) 심사 장면 S1~S6·S8·S9 다시 돌리기 (키 없음)
cd backend && uv run python -m scripts.submission_scenarios --out ../docs/submission/runs

# 3) TCP 수용 검사 (Postgres 16, 무키) — 기대값 93건
cd backend && TEST_DATABASE_URL=postgresql://kch@127.0.0.1:55433/kch_test \
  RUNNER_DATABASE_URL=$TEST_DATABASE_URL \
  .venv/bin/python ../docs/pm/api_acceptance_v14.py --backend . > tcp-v14.json
# rev1은 같은 명령에 --manifest expected_cases_v1_5_rev1.json 추가

# 4) Playwright UI-01~12 (frontend production build + PG16)
#    NEXT_PUBLIC_API_URL=http://127.0.0.1:18106 npm run build 후
.venv/bin/python docs/pm/ui_safety_browser_v2.py --help   # 하네스 사용법 확인 (v3 확장본은 final-verify/harness)
```

CI: `main c2629d0`에서 `CI`(backend·frontend)와 `Final integration (v1.5)`가 모두 success였습니다(2026-12-22 19:01 KST). 상세 run 번호는 [`final-verify/README.md`](docs/pm/runs/1222/final-verify/README.md) 1절에 있습니다.

---

## 10. 설명서(10쪽 PDF) · 데모 영상(3분 이내) 별도 제출 안내

- **설명서**: A4 정확히 **10쪽 PDF** — 저장소 [`docs/submission/떼돈_설명서.pdf`](docs/submission/떼돈_설명서.pdf) (표지·시나리오·아키텍처/Deep Agents·신규 구현 범위·평가·LIVE·RAG·음성 서버·UX/팀 기여·한계/로드맵). 제출 폼에는 제출 패키지의 `description-10p-final.pdf`를 별도 업로드합니다.
- **데모 영상**: **3분 이내**(약 2분 58초, 19컷) — 영상 파일은 저장소에 넣지 않고 제출 폼으로 별도 제출합니다. 대본·자막·촬영 목록은 저장소 [`docs/submission/DEMO_SCRIPT.md`](docs/submission/DEMO_SCRIPT.md) 및 제출 패키지의 `demo-3min-script.md` · `demo-3min-subtitles.srt` · `demo-shot-list.md`에 있습니다.
- 두 산출물 모두 이 문서의 기준 코드(`c2629d0`, 증빙 `e631fae`)와 같은 제출물이며, 영상·설명서에서 실행하지 않은 기능은 "예정·미확인"으로만 표기했습니다.
