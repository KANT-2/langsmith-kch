# Windows 로컬 개발환경 통합 설정 가이드 (떼돈 v1.5)

기준 스크립트: **`backend/scripts/setup_windows_dev.ps1`** (2026-12-22)
대상: Windows PC의 레포 클론(예: `C:\dev\ttedon-rc9-qa`) · `uv`/Python 3.12 · **PostgreSQL 18 실행 중** · 기존 `.env` 보유(일부 키 누락 가능)

> 원칙: **비밀값은 화면·로그·커밋·채팅에 남기지 않는다.** 이 스크립트는 `.env`의 **키 이름과 상태만** 출력하고, 값은 절대 출력하지 않는다.

---

## 1. 한 번에 실행

```powershell
cd C:\dev\ttedon-rc9-qa
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1
```

기본 실행이 하는 일:

1. `.env.example`의 **활성 `KEY=VALUE`** 전부를 템플릿으로 읽어 `.env`와 대조한다.
2. 기존 `.env`에 **빠진 키만** 원본 끝에 `# ── 자동 추가 … ──` 머리말과 함께 덧붙인다. 기존 줄(값·주석·순서·빈 줄)은 건드리지 않는다.
   - `.env`에 활성 `KEY=` 뿐 아니라 **주석 `# KEY=`** 로 둔 키도 "이미 있는 키"로 보고 건드리지 않는다.
3. 쓰기 전에 같은 폴더에 **`.env.bak-YYYYMMDD-HHMMSS`** 로 백업하고 UTF-8(BOM 없음)으로 저장한다. `.env`가 아예 없으면 `.env.example`을 복사해 새로 만든다.
4. **빈 값인 자체생성 비밀키만** CSPRNG(`RandomNumberGenerator`)로 생성해 채운다(이미 값이 있으면 유지).
5. **전용 테스트 DB**(기본 `ttedon_test`) 존재를 확인하고, 없으면 생성 안내(또는 `-CreateTestDb`일 때만 이름이 `*_test` 인 경우 생성)를 한다. **운영 DB는 절대 건드리지 않는다.**
6. `uv` · Python 3.12 · Node.js/npm · Playwright · PaddleOCR · FFmpeg 설치 여부를 점검하고 각각의 설치 명령을 알려준다.

다시 실행해도 안전(멱등): 이미 추가·생성된 키는 다시 덧붙이지 않는다.

---

## 2. 옵션

| 옵션 | 의미 |
|---|---|
| `-Root "C:\dev\ttedon-rc9-qa"` | 레포 루트(기본값 `C:\dev\ttedon-rc9-qa`) |
| `-DryRun` | 파일을 쓰거나 DB를 만들거나 설치하지 않고 **미리보기만** |
| `-CreateTestDb` | 전용 테스트 DB가 없을 때 `CREATE DATABASE` 실행 (이름이 `^[A-Za-z0-9_]+_test$` 일 때만) |
| `-TestDbName ttedon_test` | 테스트 DB 이름 (기본 `ttedon_test`, `*_test` 형식만 허용) |
| `-PgHost 127.0.0.1` `-PgPort 5432` `-PgUser postgres` | 로컬 PostgreSQL 접속 정보(비밀번호는 `$env:PGPASSWORD`가 있을 때만 사용, 스크립트는 저장·출력하지 않음) |
| `-InstallDeps` | `backend`에서 `uv sync --frozen` + `uv run playwright install chromium`, `frontend`에서 `npm ci` 실행 |
| `-WithOcr` | `-InstallDeps`와 함께 쓸 때 `paddleocr paddlepaddle`까지 backend venv에 설치 |

예시:

```powershell
# 미리보기
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -DryRun

# .env 안전 보완 + 테스트 DB 없으면 생성 + 의존성 설치(+선택 OCR)
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -CreateTestDb -InstallDeps -WithOcr
```

---

## 3. 안전 경계 (스크립트가 하지 않는 것)

- **기존 값 덮어쓰기 없음**: `.env`의 기존 키 값·주석·순서를 바꾸지 않는다. 빠진 키만 덧붙이고, 빈 자체생성 키만 채운다.
- **키 값 출력 0**: 생성한 비밀값·기존 비밀값·psql 비밀번호를 콘솔/로그에 쓰지 않는다.
- **외부발급 키는 만들지 않음**: `OPENAI_API_KEY`, `LANGSMITH_API_KEY` 같은 키는 빈칸으로 두거나 안내만 한다 — 직접 채운다.
- **운영 DB 무변경**: `DROP`/`DELETE` 없음. `CREATE DATABASE`는 `-CreateTestDb`일 때 **이름이 `*_test` 인 DB만**.
- **`DATABASE_URL` 무변경**: 스크립트는 `.env`의 `DATABASE_URL`을 바꾸지 않는다. 테스트에는 `TEST_DATABASE_URL` / `RUNNER_DATABASE_URL`만 사용한다.
- `.env`는 `.gitignore` 대상인지 `git check-ignore`로 확인해 경고한다(커밋 금지).
- PowerShell 스크립트 파일은 Windows PowerShell 5.1에서도 한글이 깨지지 않도록 UTF-8(BOM)으로 저장한다.

---

## 4. 자체생성 비밀키 (빈칸일 때만 CSPRNG 생성)

| 키 | 생성 | 비고 |
|---|---|---|
| `CONNECTOR_TOKEN_KEY` | `token_urlsafe(32)` (256-bit) | 사용자별 연결 토큰 암호화 키. 운영에서 32바이트+ 필수 |
| `INTERNAL_TICK_TOKEN` | `token_urlsafe(24)` | `POST /api/internal/tick` 검증 토큰(16자+) |
| `VOICE_SERVER_TOKEN` | `token_urlsafe(32)` | 독립 음성 서버 `/v1/*` Bearer 토큰 |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` | **자동 생성 안 함** | 반드시 **쌍**이어야 해서. 푸시 미사용이면 빈칸 유지 |
| `DATABASE_URL` | **자동 생성 안 함** | DB가 주는 연결 문자열 |

> 참고: 요청 메모에 있던 `SESSION_SECRET` · `CONNECTOR_TOKEN_SECRET` 이름은 이 저장소의 `.env.example`/`backend/app/config.py`에 **없다**(현재 코드베이스의 실제 키는 위 표의 `CONNECTOR_TOKEN_KEY` 등). 세션 토큰은 서버가 요청마다 CSPRNG로 만들고 해시만 저장하므로 별도 세션 비밀키를 두지 않는다. 기존 `.env`에 예전 이름의 키가 있어도 스크립트는 건드리지 않는다.

---

## 5. 전용 테스트 DB (`ttedon_test`)

테스트는 **운영 DB가 아닌 전용 테스트 DB**에서만 돈다.

```powershell
# .env.example 안내와 같은 값 (로컬 전용, 비밀번호는 본인 로컬 설정에 맞게)
$env:TEST_DATABASE_URL   = "postgresql://postgres@127.0.0.1:5432/ttedon_test"
$env:RUNNER_DATABASE_URL = $env:TEST_DATABASE_URL
```

- 존재 확인: 스크립트가 `psql ... -tAc "SELECT 1 FROM pg_database WHERE datname='ttedon_test'"`로 확인.
- 없을 때 생성: `-CreateTestDb` 옵션 또는 직접 `createdb -h 127.0.0.1 -p 5432 -U postgres ttedon_test`
- 스크립트는 연결 확인만 하고 **어떤 테이블·데이터도 지우거나 만들지 않는다**(스키마는 테스트/앱 시작 시 `init_db`가 생성).
- PostgreSQL 18 서비스가 실행 중인지 `Get-Service *postgres*`로 점검해 안내한다.

---

## 6. 도구 점검 항목과 설치 가이드

| 도구 | 확인 방법 | 없을 때 설치 |
|---|---|---|
| `uv` | `uv --version` | `powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"` 또는 `py -3.12 -m pip install uv` |
| Python 3.12 | `uv python find 3.12` / `py -3.12 --version` | `uv python install 3.12` |
| Node.js / npm | `node --version`, `npm --version` | `winget install OpenJS.NodeJS.LTS` (새 터미널) |
| Playwright (Python) | `backend\.venv`에서 `import playwright` | `cd backend; uv pip install playwright; uv run playwright install chromium` |
| Playwright 브라우저 | `%LOCALAPPDATA%\ms-playwright\chromium*` | `cd backend; uv run playwright install chromium` |
| 프런트 Playwright | `frontend\node_modules\@playwright` | `cd frontend; npm ci; npx playwright install chromium` |
| PaddleOCR (선택) | `backend\.venv`에서 `import paddleocr` | `cd backend; uv pip install paddleocr paddlepaddle` (또는 `-InstallDeps -WithOcr`) |
| FFmpeg (선택) | `ffmpeg -version` | `winget install Gyan.FFmpeg` (새 터미널) |

---

## 7. 실행 뒤 할 일

1. `.env`를 열어 **외부발급 키**를 직접 채운다(채팅·커밋·스크린샷 금지): `OPENAI_API_KEY`, `LANGSMITH_API_KEY` 등. (비우면 규칙 기반·무키 모드로 돈다.)
2. 백엔드 무키 회귀:

   ```powershell
   cd backend
   uv sync --frozen
   uv run pytest -q
   ```

3. 로컬 실행:

   ```powershell
   cd backend
   uv run uvicorn app.main:app --reload
   ```

4. 프런트:

   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```

---

## 8. 관련 문서

- `docs/ENV_AND_VOICE_SETUP.md` — `.env.example` 전수 분류표·음성 6종 설정·붙여넣기용 `.env` 보완 스니펫
- `docs/pm/RUN_WINDOWS_1222.md` — Windows PowerShell 실행 명령(LIVE·RAG·국가법령 등)
- `docs/pm/OCR_GUIDE.md` — PaddleOCR 설치·한계
- `docs/voice/VOICE_6_SETUP.md` — 무료 로컬 음성
