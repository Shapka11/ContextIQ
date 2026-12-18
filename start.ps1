param([string]$Archive = "", [switch]$Restore)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($env:OS -ne "Windows_NT") {
    Write-Host "ОС: Unix; передаю запуск системному Bash…"
    $UnixArgs = @()
    if ($Restore) { $UnixArgs += "--restore" }
    if ($Archive) { $UnixArgs += $Archive }
    & bash (Join-Path $PSScriptRoot "start.sh") @UnixArgs
    exit $LASTEXITCODE
}
Write-Host "ОС: Windows ($env:PROCESSOR_ARCHITECTURE); Docker Desktop с Linux containers"
function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker завершился с ошибкой: $LASTEXITCODE" }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Установите и запустите Docker Desktop: https://www.docker.com/products/docker-desktop/"
}
Invoke-Docker compose version
& docker info *> $null
if ($LASTEXITCODE -ne 0) {
    $DockerDesktop = Join-Path $env:ProgramFiles "Docker/Docker/Docker Desktop.exe"
    if (Test-Path $DockerDesktop) { Start-Process $DockerDesktop }
    Write-Host "Ожидаю Docker Desktop…"
    for ($Attempt = 0; $Attempt -lt 60; $Attempt++) {
        Start-Sleep -Seconds 2
        & docker info *> $null
        if ($LASTEXITCODE -eq 0) { break }
    }
    if ($LASTEXITCODE -ne 0) { throw "Запустите Docker Desktop и повторите команду." }
}
$ContainerOS = & docker info --format '{{.OSType}}'
if ($ContainerOS.Trim() -ne "linux") { throw "Переключите Docker Desktop на Linux containers." }
New-Item -ItemType Directory -Force -Path ".local/ml/models", ".local/asr" | Out-Null
if (-not $Archive -and ($Restore -or -not (Test-Path -LiteralPath "models/review-neural.pt" -PathType Leaf))) {
    $Found = Get-ChildItem -Path "contextiq-weights-*.tar.gz" -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
    if ($Found) { $Archive = $Found.FullName }
}
$Mounts = @()
$RestoreArgs = @()
if ($Archive) {
    $Archive = (Resolve-Path $Archive).Path
    $Mounts = @("--volume", "${Archive}:/restore/weights.tar.gz:ro")
    $RestoreArgs = @("--archive", "/restore/weights.tar.gz")
}
if ($Restore) { $RestoreArgs += "--force" }
Write-Host "Подготавливаю сервис моделей (первый запуск требует интернета)…"
Invoke-Docker compose --profile local build ai-service
Invoke-Docker compose --profile local run --rm --no-deps --volume "${PSScriptRoot}:/workspace" @Mounts --workdir /workspace --entrypoint python ai-service scripts/prepare_review_models.py @RestoreArgs
$env:MODELS_VERSION = (Get-Content ".local/ml/models/version.txt" -Raw).Trim()
if ($env:MODELS_VERSION.StartsWith("reviews-neural-") -or $env:MODELS_VERSION.StartsWith("reviews-six-") -or $env:MODELS_VERSION.StartsWith("reviews-spectrum-")) {
    $env:CONTEXTIQ_EMOTION_MODE = "demo"
    $env:CONTEXTIQ_REVIEW_AUDIO_DIR = ""
} elseif ($env:MODELS_VERSION.StartsWith("reviews-public-")) {
    $env:CONTEXTIQ_EMOTION_MODE = "demo"
    $env:CONTEXTIQ_REVIEW_AUDIO_DIR = "/models/$env:MODELS_VERSION"
} else {
    $env:CONTEXTIQ_EMOTION_MODE = "local"
    $env:CONTEXTIQ_REVIEW_AUDIO_DIR = ""
}
Invoke-Docker compose --profile local up --build --wait --wait-timeout 240
if ($env:MODELS_VERSION.StartsWith("reviews-spectrum-")) {
    Invoke-Docker compose --profile local exec -T ai-service python -m app.check_spectrum
}
Write-Host "ContextIQ готов: http://localhost:5173"
if ($env:CONTEXTIQ_NO_BROWSER -ne "1") { Start-Process "http://localhost:5173" }
