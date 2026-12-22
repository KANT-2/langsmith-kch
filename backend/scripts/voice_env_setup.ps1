# 떼돈 무료 로컬 음성 + .env 한 번에 설정 (Windows PowerShell)
#
#   cd backend
#   powershell -ExecutionPolicy Bypass -File scripts\voice_env_setup.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\voice_env_setup.ps1 -PreviewOnly   # .env 미리보기(파일 안 씀)
#   powershell -ExecutionPolicy Bypass -File scripts\voice_env_setup.ps1 -SkipInstall   # 패키지 설치 건너뜀
#
# 하는 일:
#   1) 레포 루트 .env를 절대 덮어쓰지 않고, .env.example의 빠진 키만 끝에 추가한다
#      - 쓰기 전에 .env.bak-YYYYMMDD-HHMMSS 백업 · UTF-8(BOM 없음) · 다시 실행해도 안전(멱등)
#      - 기존 값·주석·순서·빈 줄은 그대로 · 추가한 키 이름만 출력(값은 출력하지 않음)
#   2) CPU/CUDA 자동 구분(nvidia-smi) → 새로 추가하는 VOICE_LOCAL_DEVICE에만 반영(기존 값은 안 바꿈)
#   3) 모델 캐시 재사용(VOICE_MODEL_CACHE · HF_HOME) → 이미 받은 whisper·MeloTTS 모델은 다시 안 받는다
#   4) requirements-voice-local.txt + silero-vad 설치(선택, 실패해도 음량 VAD로 계속)
#   5) voice_local_setup.py --download → voice_local_check.py 로 실제 로컬 음성 점검
#
# 주의: 실제 마이크·스피커 청취, MeloTTS 합성 실패(OOM)는 사용자 PC에서 이 스크립트가 출력하는
#       voice_local_check.py 로그로 확인한다. 이 스크립트는 값을 꾸며내지 않는다.
param(
    [string]$Root = "",
    [string]$CacheDir = "",
    [string]$SttModel = "small",
    [ValidateSet("auto", "cpu", "cuda")]
    [string]$Device = "auto",
    [switch]$PreviewOnly,
    [switch]$SkipInstall,
    [switch]$SkipCheck
)

$ErrorActionPreference = "Stop"

if (-not $Root) {
    $scriptsDir = $PSScriptRoot
    $backendDir = Split-Path -Parent $scriptsDir
    $Root = Split-Path -Parent $backendDir
} else {
    $backendDir = Join-Path $Root "backend"
}
$Root = (Resolve-Path -LiteralPath $Root).Path
$backendDir = (Resolve-Path -LiteralPath $backendDir).Path
$envPath = Join-Path $Root ".env"
$examplePath = Join-Path $Root ".env.example"
if (-not $CacheDir) {
    if ($env:VOICE_MODEL_CACHE) { $CacheDir = $env:VOICE_MODEL_CACHE }
    elseif ($env:LOCALAPPDATA) { $CacheDir = Join-Path $env:LOCALAPPDATA "ttedon-voice" }
    elseif ($env:XDG_CACHE_HOME) { $CacheDir = Join-Path $env:XDG_CACHE_HOME "ttedon-voice" }
    else { $CacheDir = Join-Path $HOME ".cache/ttedon-voice" }
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Get-AutoDevice {
    # NVIDIA GPU(nvidia-smi)가 실제로 응답하면 cuda, 아니면 cpu (정직한 자동 구분)
    $cmd = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if (-not $cmd) { return "cpu" }
    try {
        $null = & nvidia-smi -L 2>$null
        if ($LASTEXITCODE -eq 0) { return "cuda" }
    } catch { }
    return "cpu"
}

function Read-ExampleTemplate {
    param([string]$Path)
    # .env.example의 활성 대입(KEY=VALUE)만 순서대로. 주석 줄(# KEY=)은 템플릿이 아니다.
    $template = [ordered]@{}
    foreach ($line in [System.IO.File]::ReadAllLines($Path, [System.Text.Encoding]::UTF8)) {
        if ($line -match '^([A-Z][A-Z0-9_]+)=(.*)$') {
            if (-not $template.Contains($matches[1])) { $template[$matches[1]] = $line }
        }
    }
    return $template
}

function Update-EnvFromExample {
    param(
        [string]$EnvPath,
        [string]$Example,
        [System.Collections.IDictionary]$Template,
        [hashtable]$Overrides,
        [bool]$Preview
    )
    if (-not (Test-Path -LiteralPath $Example)) {
        throw "ERROR: .env.example 없음 → $Example (레포 루트 경로를 확인하세요)"
    }
    $created = $false
    if (-not (Test-Path -LiteralPath $EnvPath)) {
        if ($Preview) {
            Write-Host "[미리보기] .env가 없어 .env.example에서 새로 만들 예정: $EnvPath"
            return @()
        }
        # 새 .env는 .env.example 사본으로 만든다(기존 파일은 절대 건드리지 않는다)
        $seed = [System.IO.File]::ReadAllText($Example, [System.Text.Encoding]::UTF8)
        [System.IO.File]::WriteAllText($EnvPath, $seed, $utf8NoBom)
        $created = $true
        Write-Host "새 .env를 .env.example에서 만들었어요: $EnvPath"
    }

    # 1) 기존 .env에서 이미 있는 키 (활성 KEY= · 주석 # KEY= 모두 '있는 키'로 보고 건드리지 않는다)
    $raw = [System.IO.File]::ReadAllText($EnvPath, [System.Text.Encoding]::UTF8)
    $lines = @($raw -split "\r?\n")
    $existing = @{}
    foreach ($line in $lines) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=') { $existing[$matches[1]] = $true }
        elseif ($line -match '^\s*#\s*([A-Za-z_][A-Za-z0-9_]*)\s*=') { $existing[$matches[1]] = $true }
    }

    # 2) 빠진 키만 순서대로 모은다 (값은 .env.example 기본값, Overrides에 있으면 그 값)
    $missing = New-Object System.Collections.Generic.List[string]
    $addedNames = New-Object System.Collections.Generic.List[string]
    foreach ($key in $Template.Keys) {
        if ($existing.ContainsKey($key)) { continue }
        $line = $Template[$key]
        if ($Overrides -and $Overrides.ContainsKey($key)) { $line = "$key=$($Overrides[$key])" }
        $missing.Add($line)
        $addedNames.Add($key)
    }

    $changedExisting = 0
    if ($created -and $Overrides) {
        # 방금 우리가 만든 .env에 한해서만: 템플릿 기본값(또는 빈 값)인 데다 감지값(Overrides)이 있으면 그 값으로
        for ($i = 0; $i -lt $lines.Length; $i++) {
            if ($lines[$i] -match '^([A-Z][A-Z0-9_]+)=(.*)$') {
                $k = $matches[1]
                $cur = $matches[2]
                $defaultVal = ($Template[$k] -split '=', 2)[1]
                if ($Overrides.ContainsKey($k) -and ($cur -eq "" -or $cur -eq $defaultVal)) {
                    $lines[$i] = "$k=$($Overrides[$k])"
                    $changedExisting += 1
                }
            }
        }
    }

    if ($missing.Count -eq 0 -and $changedExisting -eq 0) {
        Write-Host ".env에 빠진 키가 없어요. (템플릿 활성 키 $($Template.Count)개 모두 있음) — 아무것도 바꾸지 않았어요."
        return @()
    }
    if ($addedNames.Count -gt 0) {
        Write-Host "추가할 빠진 키 $($addedNames.Count)개: $($addedNames -join ', ')"
    }
    if ($Preview) {
        Write-Host "([미리보기] 파일은 쓰지 않았어요)"
        return $addedNames.ToArray()
    }

    if (-not $created) {
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backup = "$EnvPath.bak-$stamp"
        Copy-Item -LiteralPath $EnvPath -Destination $backup
        Write-Host "백업: $backup"
    }
    $text = ($lines -join "`r`n").TrimEnd()
    if ($missing.Count -gt 0) {
        $stamp2 = Get-Date -Format "yyyyMMdd-HHmmss"
        $header = "# ── 자동 추가: .env.example에 있던 빠진 키 ($stamp2) ──"
        $text = $text + "`r`n`r`n" + $header + "`r`n" + ($missing -join "`r`n")
    }
    [System.IO.File]::WriteAllText($EnvPath, $text + "`r`n", $utf8NoBom)
    Write-Host "완료: 기존 줄은 그대로, 빠진 키 $($missing.Count)개 추가 (UTF-8 BOM 없음)"
    Write-Host "※ 빈 값으로 추가된 키(API 키·토큰 등)는 직접 채우세요. 주석(# KEY=)으로 둔 키는 건드리지 않았어요."
    return $addedNames.ToArray()
}

# ── 1) .env: 빠진 키만 추가 ────────────────────────────────────────────────
$device = if ($Device -eq "auto") { Get-AutoDevice } else { $Device }
if ($Device -eq "auto") {
    Write-Host "장치 자동 감지: $device (nvidia-smi $(if ($device -eq 'cuda') { '응답' } else { '없음 → CPU' }))"
}
$template = Read-ExampleTemplate -Path $examplePath
$overrides = @{ "VOICE_LOCAL_DEVICE" = $device; "VOICE_MODEL_CACHE" = $CacheDir }
$added = Update-EnvFromExample -EnvPath $envPath -Example $examplePath -Template $template -Overrides $overrides -Preview ([bool]$PreviewOnly)
if ($PreviewOnly) { exit 0 }

# ── 2) 모델 캐시 재사용 ────────────────────────────────────────────────────
$env:VOICE_MODEL_CACHE = $CacheDir
if (-not $env:HF_HOME) { $env:HF_HOME = Join-Path $CacheDir "huggingface" }
$env:PYTHONUTF8 = "1"
foreach ($sub in @("whisper", "melo", "silero", "openvoice", "huggingface")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $CacheDir $sub) | Out-Null
}
Write-Host "모델 캐시: $CacheDir (VOICE_MODEL_CACHE) · HF_HOME=$env:HF_HOME — 이미 받은 모델은 재사용해요."

# ── 3) 패키지 설치 + 모델 준비 + 점검 ─────────────────────────────────────
Push-Location -LiteralPath $backendDir
try {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host "uv가 없어 설치합니다 (py -3.12 -m pip install uv)"
        py -3.12 -m pip install uv
    }
    $venvPy = Join-Path $backendDir ".venv\Scripts\python.exe"
    $uvTarget = @()
    if (Test-Path -LiteralPath $venvPy) { $uvTarget = @("--python", $venvPy) }
    if (-not $SkipInstall) {
        Write-Host "설치: requirements-voice-local.txt (faster-whisper · av<19 · MeloTTS)"
        & uv pip install @uvTarget -r requirements-voice-local.txt
        if ($LASTEXITCODE -ne 0) { throw "requirements-voice-local.txt 설치 실패 (exit $LASTEXITCODE)" }
        Write-Host "설치: silero-vad (선택 — 실패해도 음량 VAD로 계속 동작)"
        & uv pip install @uvTarget silero-vad
        if ($LASTEXITCODE -ne 0) { Write-Host "silero-vad 설치 실패 — 음량 VAD(energy_rms)로 동작합니다." }
    } else {
        Write-Host "(-SkipInstall) 패키지 설치를 건너뜁니다."
    }

    & uv run python scripts\voice_local_setup.py --download --stt-model $SttModel --cache-dir $CacheDir
    $setupCode = $LASTEXITCODE
    if ($setupCode -ne 0) {
        Write-Host "voice_local_setup.py 실패 (exit $setupCode) — 출력된 누락 패키지/원인을 확인하세요."
        exit $setupCode
    }
    if ($SkipCheck) {
        Write-Host "(-SkipCheck) voice_local_check.py를 건너뜁니다."
        exit 0
    }
    & uv run python scripts\voice_local_check.py --out ..\docs\pm\runs\voice_local
    $checkCode = $LASTEXITCODE
    if ($checkCode -eq 0) {
        Write-Host "완료: 로컬 음성 점검 통과 · 결과 ..\docs\pm\runs\voice_local"
    } else {
        Write-Host "voice_local_check.py 종료 코드 $checkCode — 생성된 로그를 확인하세요."
    }
    exit $checkCode
}
finally {
    Pop-Location
}
