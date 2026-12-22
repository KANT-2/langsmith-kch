# 떼돈 무료 로컬 음성 설치 (Windows PowerShell)
#   cd backend
#   powershell -ExecutionPolicy Bypass -File scripts\voice_local_setup.ps1
param(
    [string]$CacheDir = "$env:LOCALAPPDATA\ttedon-voice",
    [string]$SttModel = "small",
    [switch]$CheckOnly
)
$ErrorActionPreference = "Stop"
$env:VOICE_MODEL_CACHE = $CacheDir

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    py -3.12 -m pip install uv
}
uv pip install -r requirements-voice-local.txt
# 선택: 발화 감지 (없으면 음량 VAD로 자동 대체)
uv pip install silero-vad

if ($CheckOnly) {
    uv run python scripts\voice_local_setup.py --check --cache-dir $CacheDir
    exit $LASTEXITCODE
}
uv run python scripts\voice_local_setup.py --download --stt-model $SttModel --cache-dir $CacheDir
$code = $LASTEXITCODE
if ($code -eq 0) {
    uv run python scripts\voice_local_check.py --out ..\docs\pm\runs\voice_local
}
exit $code
