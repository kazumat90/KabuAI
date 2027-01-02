param(
    [switch]$Execute
)

$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

$logDir = Join-Path $PSScriptRoot "logs\scheduled"

New-Item -ItemType Directory `
    -Path $logDir -Force | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"

$logFile = Join-Path `
    $logDir "paper_daily_$timestamp.log"

$env:PYTHONUTF8 = "1"
$env:PYTHONUNBUFFERED = "1"

$arguments = "daily_paper_runner.py --interval 5"

if ($Execute) {
    $arguments += " --execute"
}

@(
    "===== KabuAI Daily Paper Trading ====="
    "Started: $(Get-Date -Format o)"
    "Execute: $Execute"
) | Out-File $logFile -Encoding UTF8

$process = Start-Process `
    -FilePath $python `
    -ArgumentList $arguments `
    -WorkingDirectory $PSScriptRoot `
    -RedirectStandardOutput "$logFile.stdout" `
    -RedirectStandardError "$logFile.stderr" `
    -NoNewWindow `
    -Wait `
    -PassThru

@(
    "Finished: $(Get-Date -Format o)"
    "Exit code: $($process.ExitCode)"
) | Out-File $logFile -Append -Encoding UTF8

exit $process.ExitCode
