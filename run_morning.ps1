$ErrorActionPreference = "Stop"

Set-Location D:\KabuAI

$python = "D:\KabuAI\.venv\Scripts\python.exe"

$logDir = "D:\KabuAI\logs\scheduled"

New-Item -ItemType Directory `
    -Path $logDir -Force | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"

$logFile = Join-Path $logDir "morning_$timestamp.log"

"===== KabuAI Morning Pipeline =====" |
    Out-File $logFile -Encoding UTF8

"Started: $(Get-Date -Format o)" |
    Out-File $logFile -Append -Encoding UTF8

$env:PYTHONUTF8 = "1"

$process = Start-Process `
    -FilePath $python `
    -ArgumentList "scheduled_pipeline.py --execute" `
    -WorkingDirectory "D:\KabuAI" `
    -RedirectStandardOutput "$logFile.stdout" `
    -RedirectStandardError "$logFile.stderr" `
    -NoNewWindow `
    -Wait `
    -PassThru

Get-Content "$logFile.stdout" -Encoding UTF8 |
    Out-File $logFile -Append -Encoding UTF8

Get-Content "$logFile.stderr" -Encoding UTF8 |
    Out-File $logFile -Append -Encoding UTF8

Remove-Item "$logFile.stdout", "$logFile.stderr"

"Finished: $(Get-Date -Format o)" |
    Out-File $logFile -Append -Encoding UTF8

"Exit code: $($process.ExitCode)" |
    Out-File $logFile -Append -Encoding UTF8

exit $process.ExitCode
