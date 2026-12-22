# 떼돈 v1.5 — Windows 로컬 개발환경 통합 점검/안전 설정 스크립트
#   · .env.example 전수 대조 → 기존 .env 백업 후 "빠진 키만" 추가 (기존 값·주석·순서 유지, 덮어쓰기 0)
#   · .env의 빈 자체생성 비밀키(CSPRNG)만 자동 생성 (기존 값 유지, 키 값은 화면·로그에 절대 출력하지 않음)
#   · 전용 테스트 DB(기본 ttedon_test, 이름이 *_test 인 것만) 존재 확인/생성 안내 (운영 DB 무변경)
#   · uv · Python 3.12 · Node.js · Playwright · PaddleOCR · FFmpeg 설치 여부 점검 + 설치 가이드/옵션
#
# 사용 예 (레포 루트 기준):
#   powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1
#   powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -Root "C:\dev\ttedon-rc9-qa"
#   powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -DryRun        # 미리보기만
#   powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -CreateTestDb  # ttedon_test 없으면 생성
#   powershell -ExecutionPolicy Bypass -File backend\scripts\setup_windows_dev.ps1 -InstallDeps   # uv sync·npm ci·playwright
#   ... -InstallDeps -WithOcr   # PaddleOCR(paddleocr paddlepaddle)까지 이 백엔드 venv에 설치
#
# 경계:
#   · API 키 같은 [외부발급] 값은 만들 수 없다 — 빈칸으로만 추가하고 키 이름만 안내한다.
#   · 운영 DB 파괴 금지: DROP/DELETE 없음. CREATE DATABASE는 -CreateTestDb일 때 이름이 *_test 일 때만.
#   · 이 스크립트는 DATABASE_URL 값을 바꾸지 않는다. 테스트에는 TEST_DATABASE_URL/RUNNER_DATABASE_URL만 쓴다.

param(
    [string]$Root = "C:\dev\ttedon-rc9-qa",
    [switch]$DryRun,
    [switch]$CreateTestDb,
    [string]$TestDbName = "ttedon_test",
    [string]$PgHost = "127.0.0.1",
    [int]$PgPort = 5432,
    [string]$PgUser = "postgres",
    [switch]$InstallDeps,
    [switch]$WithOcr
)

$ErrorActionPreference = "Stop"

function Write-Section([string]$Text) {
    Write-Host ""
    Write-Host ("=== " + $Text + " ===") -ForegroundColor Cyan
}
function Write-OK([string]$Text)    { Write-Host ("  [OK]   " + $Text) -ForegroundColor Green }
function Write-Note([string]$Text)  { Write-Host ("  [INFO] " + $Text) }
function Write-Warn2([string]$Text) { Write-Host ("  [WARN] " + $Text) -ForegroundColor Yellow }
function Write-Bad([string]$Text)   { Write-Host ("  [MISS] " + $Text) -ForegroundColor Red }

function New-UrlSafeToken([int]$ByteCount) {
    # CSPRNG (암호학적 난수). 값은 절대 출력하지 않는다.
    $buf = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($buf)
    } finally {
        $rng.Dispose()
    }
    return ([Convert]::ToBase64String($buf)).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Test-Tool([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

# ─────────────────────────────────────────────────────────────────────────────
# 0. 레포 루트 확인
# ─────────────────────────────────────────────────────────────────────────────
Write-Section "0. 레포 루트 확인"
if (-not (Test-Path -LiteralPath $Root)) {
    Write-Bad "레포 루트가 없습니다: $Root  (-Root 로 경로를 지정하세요. 예: -Root C:\dev\ttedon-rc9-qa)"
    exit 1
}
$Root = (Resolve-Path -LiteralPath $Root).Path
$EnvPath = Join-Path $Root ".env"
$ExamplePath = Join-Path $Root ".env.example"
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"

if (-not (Test-Path -LiteralPath $ExamplePath)) {
    Write-Bad ".env.example 이 없습니다: $ExamplePath (레포 루트가 맞는지 확인하세요)"
    exit 1
}
if (-not (Test-Path -LiteralPath $BackendDir)) {
    Write-Bad "backend 폴더가 없습니다: $BackendDir (레포 루트가 맞는지 확인하세요)"
    exit 1
}
Write-OK "루트: $Root"
if ($DryRun) { Write-Warn2 "DryRun 모드 — 파일을 쓰거나 설치하지 않고 결과만 미리 보여줍니다." }

# ─────────────────────────────────────────────────────────────────────────────
# 1. .env.example 전수 대조 → 기존 .env 백업 후 빠진 키만 추가
# ─────────────────────────────────────────────────────────────────────────────
Write-Section "1. .env.example ↔ .env 대조 (빠진 키만 추가 · 덮어쓰기 없음)"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$templateLines = [System.IO.File]::ReadAllLines($ExamplePath, [System.Text.Encoding]::UTF8)
$template = New-Object System.Collections.Specialized.OrderedDictionary
$templateTag = @{}
$lastTag = ""
foreach ($line in $templateLines) {
    if ($line -match '^\s*#\s*(\[.*)$') { $lastTag = $line }
    if ($line -match '^([A-Z][A-Z0-9_]+)=(.*)$') {
        $k = $matches[1]
        if (-not $template.Contains($k)) {
            $template.Add($k, $line)
            $templateTag[$k] = $lastTag
        }
    }
}
Write-Note ("템플릿 활성 키: " + $template.Count + "개 (.env.example)")

$envCreated = $false
if (-not (Test-Path -LiteralPath $EnvPath)) {
    if ($DryRun) {
        Write-Warn2 ".env 없음 → DryRun이라 만들지 않음. 실제 실행 시 .env.example 복사본으로 새 .env를 만듭니다."
        $lines = @($templateLines)
    } else {
        Copy-Item -LiteralPath $ExamplePath -Destination $EnvPath
        $envCreated = $true
        Write-OK "새 .env를 .env.example에서 만들었습니다(빈칸은 직접 채우세요)."
        $lines = @([System.IO.File]::ReadAllLines($EnvPath, [System.Text.Encoding]::UTF8))
    }
} else {
    $rawEnv = [System.IO.File]::ReadAllText($EnvPath, [System.Text.Encoding]::UTF8)
    $lines = @($rawEnv -split "\r?\n")
    if ($lines.Count -gt 1 -and $lines[$lines.Count - 1] -eq "") {
        $lines = @($lines[0..($lines.Count - 2)])
    }
}

# 기존 .env에서 "있는 키" = 활성 대입(KEY=)과 주석 대입(# KEY=) 모두 (건드리지 않는다)
$existing = @{}
$commentedKeys = @{}
foreach ($line in $lines) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=') {
        $existing[$matches[1]] = $true
    } elseif ($line -match '^\s*#\s*([A-Za-z_][A-Za-z0-9_]*)\s*=') {
        $k = $matches[1]
        $existing[$k] = $true
        $commentedKeys[$k] = $true
    }
}

$missingLines = New-Object System.Collections.Generic.List[string]
$missingNames = New-Object System.Collections.Generic.List[string]
foreach ($key in $template.Keys) {
    if (-not $existing.ContainsKey($key)) {
        $missingLines.Add([string]$template[$key])
        $missingNames.Add([string]$key)
    }
}

if ($missingNames.Count -eq 0) {
    Write-OK ".env에 빠진 키가 없습니다. (템플릿 활성 키 $($template.Count)개 모두 존재)"
} else {
    Write-Note ("빠진 키 " + $missingNames.Count + "개(이름만 표시): " + ($missingNames -join ", "))
    Write-Note "값은 .env.example의 기본값(비밀은 빈칸)으로 추가합니다. 기존 값·주석·순서는 그대로 둡니다."
}

# ─────────────────────────────────────────────────────────────────────────────
# 2. .env의 빈 자체생성 비밀키만 CSPRNG로 생성 (기존 값 유지 · 값 출력 0)
# ─────────────────────────────────────────────────────────────────────────────
Write-Section "2. 자체생성 비밀키 (빈칸일 때만 CSPRNG 생성 · 값은 표시하지 않음)"
# .env.example의 [자체생성] 키 중 이 앱에서 무작위 토큰으로 바로 만들 수 있는 것들.
#  - CONNECTOR_TOKEN_KEY: 32바이트 이상 (app/config.py: 운영 필수)
#  - INTERNAL_TICK_TOKEN: 16자 이상 (스케줄러 켤 때 필수)
#  - VOICE_SERVER_TOKEN: 독립 음성 서버 Bearer 토큰
#  - VAPID_PUBLIC_KEY/PRIVATE_KEY: 반드시 "쌍"이어야 해서 자동 생성하지 않음 (아래 안내)
#  - DATABASE_URL: DB가 주는 연결 문자열 — 자동 생성 대상 아님
# (참고: SESSION_SECRET · CONNECTOR_TOKEN_SECRET 이름은 이 코드베이스의 .env.example/설정에 없다.
#  세션 토큰은 서버가 매번 CSPRNG로 만들고 해시만 저장하므로 별도 세션 비밀키가 필요 없다.)
$selfGenBytes = [ordered]@{
    "CONNECTOR_TOKEN_KEY" = 32
    "INTERNAL_TICK_TOKEN" = 24
    "VOICE_SERVER_TOKEN"  = 32
}
$generatedNames = New-Object System.Collections.Generic.List[string]
$keptNames = New-Object System.Collections.Generic.List[string]
$commentedSecretNames = New-Object System.Collections.Generic.List[string]

# 템플릿에 없는 키는 새로 만들지 않는다 (전수 대조 결과에만 반응)
$workLines = New-Object System.Collections.Generic.List[string]
foreach ($line in $lines) { $workLines.Add([string]$line) }

if ($missingLines.Count -gt 0 -and -not $DryRun) {
    if ($workLines.Count -gt 0 -and $workLines[$workLines.Count - 1] -ne "") { $workLines.Add("") }
    $stampHeader = Get-Date -Format "yyyyMMdd-HHmmss"
    $workLines.Add("# ── 자동 추가: .env.example에 있던 빠진 키 ($stampHeader) ──")
    foreach ($m in $missingLines) { $workLines.Add($m) }
} elseif ($missingLines.Count -gt 0 -and $DryRun) {
    foreach ($m in $missingLines) {
        $workLines.Add($m)
    }
}

$envTouched = ($missingLines.Count -gt 0 -and -not $DryRun) -or $envCreated
foreach ($key in $selfGenBytes.Keys) {
    if (-not $template.Contains($key)) { continue }
    $idx = -1
    $empty = $false
    for ($i = 0; $i -lt $workLines.Count; $i++) {
        if ($workLines[$i] -match ('^\s*' + [regex]::Escape($key) + '\s*=\s*(.*)$')) {
            $idx = $i
            $val = $matches[1].Trim()
            if ($val -eq "") { $empty = $true }
            break
        }
    }
    if ($idx -lt 0) {
        if ($commentedKeys.ContainsKey($key)) {
            $commentedSecretNames.Add($key)
        }
        continue
    }
    if (-not $empty) {
        $keptNames.Add($key)
        continue
    }
    if ($DryRun) {
        $generatedNames.Add($key)
        continue
    }
    $token = New-UrlSafeToken ([int]$selfGenBytes[$key])
    $workLines[$idx] = ($key + "=" + $token)
    $generatedNames.Add($key)
    $envTouched = $true
    $token = $null
}

if ($generatedNames.Count -eq 0) {
    Write-Note "생성할 빈 비밀키가 없습니다."
} else {
    if ($DryRun) {
        Write-Note ("DryRun: 빈 값을 이렇게 생성했을 키(이름만): " + ($generatedNames -join ", "))
    } else {
        Write-OK ("빈 값이던 비밀키 " + $generatedNames.Count + "개를 CSPRNG로 생성해 .env에 기록했습니다(값 비공개): " + ($generatedNames -join ", "))
    }
}
if ($keptNames.Count -gt 0) {
    Write-Note ("이미 값이 있어 유지(변경 없음): " + ($keptNames -join ", "))
}
if ($commentedSecretNames.Count -gt 0) {
    Write-Note ("주석(# KEY=)으로 둔 키는 건드리지 않았습니다: " + ($commentedSecretNames -join ", "))
}
if ($template.Contains("VAPID_PUBLIC_KEY") -and $template.Contains("VAPID_PRIVATE_KEY")) {
    Write-Note "VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY 는 반드시 쌍이라 자동 생성하지 않았습니다(푸시 미사용이면 빈칸 유지)."
}

if (-not $DryRun -and ($envTouched -or $missingLines.Count -gt 0 -or $generatedNames.Count -gt 0)) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $backup = "$EnvPath.bak-$stamp"
    if ((-not $envCreated) -and (Test-Path -LiteralPath $EnvPath)) {
        Copy-Item -LiteralPath $EnvPath -Destination $backup
        Write-OK "기존 .env 백업: $backup"
    }
    $text = (($workLines -join "`r`n").TrimEnd()) + "`r`n"
    [System.IO.File]::WriteAllText($EnvPath, $text, $utf8NoBom)
    Write-OK ("`.env 저장 완료 (UTF-8 BOM 없음). 백업: " + $backup)
} elseif ($DryRun -and ($missingLines.Count -gt 0 -or $generatedNames.Count -gt 0)) {
    Write-Note "DryRun — .env 파일과 백업은 만들지 않았습니다."
} else {
    Write-OK ".env 변경 없음."
}
if ((Test-Tool "git") -and (Test-Path -LiteralPath (Join-Path $Root ".git")) -and (Test-Path -LiteralPath $EnvPath)) {
    & git -C $Root check-ignore -q ".env" 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-OK ".env 는 gitignore 대상(커밋되지 않음)"
    } else {
        Write-Warn2 ".env 가 gitignore 대상이 아닌 것 같습니다 — 커밋하지 마세요(값에 비밀이 든다)."
    }
}

# ─────────────────────────────────────────────────────────────────────────────
# 3. 전용 테스트 DB(ttedon_test) 확인/생성 안내 — 운영 DB 무변경
# ─────────────────────────────────────────────────────────────────────────────
Write-Section "3. 전용 테스트 DB 확인 (운영 DB 파괴 금지 · 이름이 *_test 일 때만 생성)"
$testDbSafe = ($TestDbName -match '^[A-Za-z0-9_]+_test$')
if (-not $testDbSafe) {
    Write-Warn2 "TestDbName '$TestDbName' 이(가) *_test 형식이 아니어서 DB 생성/확인 대상에서 제외합니다. (운영 DB 보호)"
}
Write-Note "이 스크립트는 DATABASE_URL 을 바꾸지 않습니다. 테스트에는 TEST_DATABASE_URL / RUNNER_DATABASE_URL 만 사용하세요."
Write-Note ('예: $env:TEST_DATABASE_URL = "postgresql://' + $PgUser + '@' + $PgHost + ':' + $PgPort + '/' + $TestDbName + '"')

$pgServices = @()
try {
    $pgServices = @(Get-Service -Name "*postgres*" -ErrorAction SilentlyContinue)
} catch { $pgServices = @() }
if ($pgServices.Count -gt 0) {
    $running = @($pgServices | Where-Object { $_.Status -eq "Running" })
    if ($running.Count -gt 0) {
        Write-OK ("PostgreSQL 서비스 실행 중: " + (($running | ForEach-Object { $_.Name }) -join ", "))
    } else {
        Write-Warn2 ("PostgreSQL 서비스가 실행 중이 아닙니다: " + (($pgServices | ForEach-Object { $_.Name }) -join ", ") + "  → 서비스 관리에서 시작하세요.")
    }
} else {
    Write-Note "Windows 서비스 이름으로 PostgreSQL을 찾지 못했습니다(직접 실행/컨테이너일 수 있음)."
}

if ($testDbSafe) {
    if (-not (Test-Tool "psql")) {
        Write-Warn2 "psql 명령이 PATH에 없습니다. PostgreSQL 18 bin 폴더(예: C:\Program Files\PostgreSQL\18\bin)를 PATH에 추가하세요."
        Write-Note  ("확인 명령: createdb -h $PgHost -p $PgPort -U $PgUser $TestDbName")
    } else {
        $pgReady = $false
        $env:PGCONNECT_TIMEOUT = "4"
        $probeArgs = @("-h", $PgHost, "-p", "$PgPort", "-U", $PgUser, "-d", "postgres", "-w", "-tAc", "SELECT 1")
        try {
            $probeOut = & psql @probeArgs 2>$null
            if ($LASTEXITCODE -eq 0 -and "$probeOut".Trim() -eq "1") { $pgReady = $true }
        } catch { $pgReady = $false }
        if (-not $pgReady) {
            Write-Warn2 "PostgreSQL 접속 확인 실패($PgHost`:$PgPort, 사용자 $PgUser). -PgUser / -PgPort 를 확인하고 서버가 실행 중인지 보세요."
            Write-Note  "비밀번호가 필요하면 먼저 `$env:PGPASSWORD` 를 설정하세요(이 스크립트는 비밀번호를 저장·출력하지 않습니다)."
        } else {
            Write-OK "PostgreSQL 접속 OK ($PgHost`:$PgPort)"
            $dbExists = $false
            $qArgs = @("-h", $PgHost, "-p", "$PgPort", "-U", $PgUser, "-d", "postgres", "-w", "-tAc",
                       "SELECT 1 FROM pg_database WHERE datname = '$TestDbName'")
            try {
                $qOut = & psql @qArgs 2>$null
                if ($LASTEXITCODE -eq 0 -and "$qOut".Trim() -eq "1") { $dbExists = $true }
            } catch { $dbExists = $false }
            if ($dbExists) {
                Write-OK "전용 테스트 DB '$TestDbName' 가 이미 있습니다. (건드리지 않음)"
            } elseif ($CreateTestDb -and -not $DryRun) {
                $cArgs = @("-h", $PgHost, "-p", "$PgPort", "-U", $PgUser, "-d", "postgres", "-w", "-tAc",
                           ('CREATE DATABASE "' + $TestDbName + '"'))
                & psql @cArgs | Out-Null
                if ($LASTEXITCODE -eq 0) {
                    Write-OK "전용 테스트 DB '$TestDbName' 생성 완료 (테스트 전용)."
                } else {
                    Write-Warn2 "생성 실패 — 수동 명령: createdb -h $PgHost -p $PgPort -U $PgUser $TestDbName"
                }
            } else {
                Write-Warn2 "전용 테스트 DB '$TestDbName' 가 없습니다."
                Write-Note  ("만들려면: createdb -h $PgHost -p $PgPort -U $PgUser $TestDbName  (또는 이 스크립트에 -CreateTestDb)")
                Write-Note  "운영 DB에는 절대 이 이름을 쓰지 마세요. 테스트는 TEST_DATABASE_URL/RUNNER_DATABASE_URL 로만 실행합니다."
            }
        }
    }
} else {
    Write-Note "TestDbName 형식이 *_test 가 아니므로 확인/생성을 건너뜁니다."
}

# ─────────────────────────────────────────────────────────────────────────────
# 4. 도구 점검: uv · Python 3.12 · Node.js · Playwright · PaddleOCR · FFmpeg
# ─────────────────────────────────────────────────────────────────────────────
Write-Section "4. 개발 도구 점검"
$missingTools = New-Object System.Collections.Generic.List[string]

# 4-1. uv
if (Test-Tool "uv") {
    $uvVer = (& uv --version 2>$null)
    Write-OK ("uv: " + $uvVer)
} else {
    Write-Bad "uv 없음 → 설치: powershell -ExecutionPolicy Bypass -c `"irm https://astral.sh/uv/install.ps1 | iex`"  (또는 py -3.12 -m pip install uv)"
    $missingTools.Add("uv")
}

# 4-2. Python 3.12
$pythonOk = $false
if (Test-Tool "uv") {
    try {
        $uvPy = & uv python find 3.12 2>$null
        if ($LASTEXITCODE -eq 0 -and "$uvPy".Trim() -ne "") {
            $pythonOk = $true
            Write-OK ("Python 3.12 (uv): " + "$uvPy".Trim())
        }
    } catch { $pythonOk = $false }
}
if (-not $pythonOk) {
    if (Test-Tool "py") {
        try {
            $pyVer = & py -3.12 --version 2>$null
            if ($LASTEXITCODE -eq 0) { $pythonOk = $true; Write-OK ("Python 3.12 (py): " + $pyVer) }
        } catch { $pythonOk = $false }
    }
}
if (-not $pythonOk) {
    Write-Bad "Python 3.12 없음 → 설치: uv python install 3.12  (또는 python.org에서 3.12 설치)"
    $missingTools.Add("python3.12")
}

$backendPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$hasBackendVenv = Test-Path -LiteralPath $backendPython

# 4-3. Node.js / npm
if (Test-Tool "node") {
    Write-OK ("Node.js: " + (& node --version 2>$null))
    if (Test-Tool "npm") { Write-OK ("npm: " + (& npm --version 2>$null)) }
    else { Write-Bad "npm 없음 → Node.js LTS 설치: winget install OpenJS.NodeJS.LTS"; $missingTools.Add("npm") }
} else {
    Write-Bad "Node.js 없음 → 설치: winget install OpenJS.NodeJS.LTS (설치 뒤 새 터미널)"
    $missingTools.Add("node")
}

# 4-4. Playwright (백엔드 Python 패키지 · 브라우저 캐시 · 프런트 node_modules)
$pwPkg = $null
if ($hasBackendVenv) {
    try {
        $pwOut = & $backendPython -c "import importlib.util; print(importlib.util.find_spec('playwright') is not None)" 2>$null
        $pwPkg = ("$pwOut".Trim() -eq "True")
    } catch { $pwPkg = $false }
}
if ($pwPkg -eq $true) {
    Write-OK "Playwright(Python 패키지): backend venv에 설치됨"
} elseif ($hasBackendVenv) {
    Write-Bad "Playwright(Python 패키지) 없음 → cd backend; uv pip install playwright; uv run playwright install chromium"
    $missingTools.Add("playwright(py)")
} else {
    Write-Note "backend\.venv 가 없어 Playwright(Python)·PaddleOCR 설치 여부는 uv sync 뒤에 확인됩니다."
}

$pwCache = Join-Path $env:LOCALAPPDATA "ms-playwright"
$chromiumDirs = @()
if (Test-Path -LiteralPath $pwCache) {
    $chromiumDirs = @(Get-ChildItem -LiteralPath $pwCache -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "chromium*" })
}
if ($chromiumDirs.Count -gt 0) {
    Write-OK ("Playwright 브라우저 캐시: " + (($chromiumDirs | ForEach-Object { $_.Name }) -join ", "))
} else {
    Write-Warn2 "Playwright Chromium 캐시 없음($pwCache) → cd backend; uv run playwright install chromium  (프런트 테스트: cd frontend; npx playwright install chromium)"
}

$frontendPw = Join-Path $FrontendDir "node_modules\@playwright"
if (Test-Path -LiteralPath $frontendPw) {
    Write-OK "프런트 Playwright node_modules 있음"
} else {
    Write-Note "프런트 의존성 미설치(node_modules\@playwright 없음) → cd frontend; npm ci (그다음 npx playwright install chromium)"
}

# 4-5. PaddleOCR (선택 · 로컬 무료 한국어 OCR)
$ocrOk = $null
if ($hasBackendVenv) {
    try {
        $ocrOut = & $backendPython -c "import importlib.util; print(importlib.util.find_spec('paddleocr') is not None)" 2>$null
        $ocrOk = ("$ocrOut".Trim() -eq "True")
    } catch { $ocrOk = $false }
}
if ($ocrOk -eq $true) {
    Write-OK "PaddleOCR: backend venv에 설치됨"
} elseif ($hasBackendVenv) {
    Write-Warn2 "PaddleOCR 미설치(선택) → 필요할 때: cd backend; uv pip install paddleocr paddlepaddle  (또는 이 스크립트에 -InstallDeps -WithOcr)"
} else {
    Write-Note "PaddleOCR(선택): backend venv 생성 뒤 확인"
}

# 4-6. FFmpeg (선택 · 음성 변환/녹음 도구)
if (Test-Tool "ffmpeg") {
    $ffLine = (& ffmpeg -version 2>$null | Select-Object -First 1)
    Write-OK ("FFmpeg: " + $ffLine)
} else {
    Write-Warn2 "FFmpeg 없음(선택) → winget install Gyan.FFmpeg  (설치 뒤 새 터미널에서 ffmpeg -version 확인)"
}

# ─────────────────────────────────────────────────────────────────────────────
# 5. 선택 설치 (-InstallDeps / -WithOcr) — 네트워크·디스크 사용에 유의
# ─────────────────────────────────────────────────────────────────────────────
if ($InstallDeps) {
    Write-Section "5. 의존성 설치 (-InstallDeps)"
    if ($DryRun) {
        Write-Note "DryRun — 설치를 실행하지 않습니다."
    } elseif (-not (Test-Tool "uv")) {
        Write-Warn2 "uv 가 없어 backend 의존성 설치를 건너뜁니다."
    } else {
        Push-Location $BackendDir
        try {
            Write-Note "cd backend; uv sync --frozen"
            & uv sync --frozen
            if ($LASTEXITCODE -eq 0) { Write-OK "backend 의존성 동기화 완료" } else { Write-Warn2 "uv sync 실패(종료 코드 $LASTEXITCODE) — uv.lock/네트워크 확인" }
            if (Test-Path -LiteralPath $backendPython) {
                Write-Note "uv run playwright install chromium"
                & uv run playwright install chromium
                if ($LASTEXITCODE -eq 0) { Write-OK "Playwright Chromium 설치 완료" } else { Write-Warn2 "playwright 설치 실패(종료 코드 $LASTEXITCODE)" }
                if ($WithOcr) {
                    Write-Note "uv pip install paddleocr paddlepaddle (선택 OCR)"
                    & uv pip install paddleocr paddlepaddle
                    if ($LASTEXITCODE -eq 0) { Write-OK "PaddleOCR 설치 완료" } else { Write-Warn2 "PaddleOCR 설치 실패(종료 코드 $LASTEXITCODE)" }
                }
            }
        } finally {
            Pop-Location
        }
        if ((Test-Tool "npm") -and (Test-Path -LiteralPath (Join-Path $FrontendDir "package.json"))) {
            Push-Location $FrontendDir
            try {
                Write-Note "cd frontend; npm ci"
                & npm ci
                if ($LASTEXITCODE -eq 0) { Write-OK "프런트 의존성 설치 완료" } else { Write-Warn2 "npm ci 실패(종료 코드 $LASTEXITCODE) — package-lock.json 확인" }
            } finally {
                Pop-Location
            }
        } else {
            Write-Warn2 "npm/프런트 package.json 이 없어 프런트 의존성 설치는 건너뜁니다."
        }
    }
} else {
    Write-Note ""
    Write-Note "의존성 설치가 필요하면: 이 스크립트에 -InstallDeps (선택 OCR까지: -InstallDeps -WithOcr)"
}

# ─────────────────────────────────────────────────────────────────────────────
# 6. 요약 + 다음 단계 (값은 출력하지 않음)
# ─────────────────────────────────────────────────────────────────────────────
Write-Section "6. 요약 / 다음 단계"
Write-Note ("빠진 키 추가: " + $missingNames.Count + "개  ·  빈 비밀키 생성: " + $generatedNames.Count + "개  ·  백업: " + $(if ($envCreated) { "새 .env 생성" } else { ".env.bak-<시각>" }))
if ($missingNames.Count -gt 0) {
    Write-Note "추가된 키(이름만): " + ($missingNames -join ", ")
}
Write-Note "외부발급 키(OPENAI_API_KEY, LANGSMITH_API_KEY 등)는 .env를 메모장/편집기로 직접 열어 채우세요 — 채팅·커밋·스크린샷 금지."
Write-Note "로컬 실행 (값은 .env에서 읽음):  cd backend; uv run uvicorn app.main:app --reload"
Write-Note "무키 회귀 점검:  cd backend; uv run pytest -q"
if ($missingTools.Count -gt 0) {
    Write-Warn2 ("아직 없는 도구: " + ($missingTools -join ", ") + "  — 위 설치 명령을 실행하세요.")
} else {
    Write-OK "필수 도구 점검 통과"
}
Write-Note "자세한 설명: docs\dev\WINDOWS_SETUP.md"
exit 0
