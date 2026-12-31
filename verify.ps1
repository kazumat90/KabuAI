param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9]+[A-Za-z0-9-]*$')]
    [string]$Phase,

    [Parameter(Mandatory = $true)]
    [ValidateRange(1, 100000)]
    [int]$ExpectedTests
)

$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Python virtual environment not found"
}

$env:PYTHONUTF8 = "1"

$phaseName = "phase" + $Phase.Replace("-", "").ToLower()

$folder = Join-Path $PSScriptRoot "verification\$phaseName"

New-Item -ItemType Directory -Force -Path $folder |
    Out-Null

$started = Get-Date
$timer = [System.Diagnostics.Stopwatch]::StartNew()

$utf8 = [System.Text.UTF8Encoding]::new($false)

function Write-Utf8 {
    param(
        [string]$Path,
        [string]$Content
    )

    [System.IO.File]::WriteAllText(
        $Path,
        $Content,
        $utf8
    )
}

function Protect-Log {
    param([string]$Content)

    $Content = $Content.Replace(
        $PSScriptRoot,
        "<PROJECT>"
    )

    if ($env:USERPROFILE) {
        $Content = $Content.Replace(
            $env:USERPROFILE,
            "<USERPROFILE>"
        )
    }

    $Content = $Content -replace `
        '(?im)^.*(?:APIPassword|X-API-KEY|Authorization|KABU_API_PASSWORD|Bearer\s+).*$',
        '<REDACTED>'

    return $Content
}

function Invoke-Verification {
    param(
        [string]$Name,
        [string]$Arguments
    )

    Write-Host ""
    Write-Host "=== $Name ===" -ForegroundColor Cyan

    $stdout = Join-Path $folder "$Name.stdout.tmp"
    $stderr = Join-Path $folder "$Name.stderr.tmp"
    $log = Join-Path $folder "$Name.log"

    $watch = [System.Diagnostics.Stopwatch]::StartNew()

    try {
        $process = Start-Process `
            -FilePath $python `
            -ArgumentList $Arguments `
            -WorkingDirectory $PSScriptRoot `
            -RedirectStandardOutput $stdout `
            -RedirectStandardError $stderr `
            -NoNewWindow `
            -Wait `
            -PassThru

        $exitCode = $process.ExitCode

        $output = [System.IO.File]::ReadAllText(
            $stdout,
            $utf8
        )

        $errors = [System.IO.File]::ReadAllText(
            $stderr,
            $utf8
        )

        $content = Protect-Log (
            $output + "`r`n" + $errors
        )

        $watch.Stop()

        $content += "`r`nEXIT_CODE: $exitCode"
        $content += "`r`nELAPSED_SECONDS: "
        $content += [math]::Round(
            $watch.Elapsed.TotalSeconds, 3
        )

        Write-Utf8 $log $content

        Write-Host $content

        return [ordered]@{
            name = $Name
            exit_code = $exitCode
            elapsed_seconds = [math]::Round(
                $watch.Elapsed.TotalSeconds, 3
            )
            status = if ($exitCode -eq 0) {
                "PASS"
            } else {
                "FAIL"
            }
        }

    } finally {

        Remove-Item $stdout, $stderr `
            -Force `
            -ErrorAction SilentlyContinue
    }
}

function Get-SourceManifest {

    $paths = @(
        git ls-files --cached --others --exclude-standard
    )

    if ($LASTEXITCODE -ne 0) {
        throw "Cannot enumerate source files"
    }

    $result = @()

    foreach ($relative in ($paths | Sort-Object -Unique)) {

        if ($relative -notmatch '\.(py|ps1|js|css|html|json|txt|toml|md|yml|yaml)$') {
            continue
        }

        if ($relative -match '^(verification|logs|data)/') {
            continue
        }

        if ($relative -match '(^|/)\.env') {
            continue
        }

        $full = Join-Path $PSScriptRoot $relative

        if (-not (Test-Path $full -PathType Leaf)) {
            continue
        }

        $hash = Get-FileHash `
            -Path $full `
            -Algorithm SHA256

        $result += [ordered]@{
            path = $relative
            sha256 = $hash.Hash.ToLower()
        }
    }

    return $result
}

$manifestBefore = @(Get-SourceManifest)

$manifestJson = ConvertTo-Json `
    -InputObject $manifestBefore `
    -Depth 5

Write-Utf8 `
    (Join-Path $folder "source_manifest.json") `
    $manifestJson

$results = @()
$testCount = 0
$testPassed = $false
$errorMessage = $null
$sourceUnchanged = $false
$overall = "FAIL"

$baseCommit = (git rev-parse HEAD).Trim()

$summaryPath = Join-Path $folder "summary.json"

Write-Utf8 $summaryPath (
    ConvertTo-Json -InputObject ([ordered]@{
        phase = $Phase
        status = "RUNNING"
        started_at = $started.ToString("o")
        base_commit = $baseCommit
    })
)

try {

    $results += Invoke-Verification `
        -Name "compile" `
        -Arguments "verification_compile.py"

    if ($results[-1].exit_code -ne 0) {
        throw "Compilation failed"
    }

    $results += Invoke-Verification `
        -Name "regression_tests" `
        -Arguments "-m unittest discover -s tests -v"

    $testLog = Get-Content `
        (Join-Path $folder "regression_tests.log") `
        -Raw -Encoding UTF8

    $matchesFound = [regex]::Matches(
        $testLog,
        '(?m)^Ran (\d+) tests? in '
    )

    if ($matchesFound.Count -eq 1) {

        $testCount = [int](
            $matchesFound[0].Groups[1].Value
        )
    }

    $testPassed = (
        $results[-1].exit_code -eq 0 -and
        $testLog -match '(?m)^OK\r?$' -and
        $testCount -eq $ExpectedTests
    )

    if (-not $testPassed) {
        throw "Regression test validation failed"
    }

    $results += Invoke-Verification `
        -Name "database_check" `
        -Arguments "verification_database.py"

    if ($results[-1].exit_code -ne 0) {
        throw "Database validation failed"
    }

    $manifestAfter = @(Get-SourceManifest)

    $afterJson = ConvertTo-Json `
        -InputObject $manifestAfter `
        -Depth 5

    $sourceUnchanged = (
        $manifestJson -ceq $afterJson
    )

    if (-not $sourceUnchanged) {
        throw "Source changed during verification"
    }

    $overall = "PASS"

} catch {

    $errorMessage = Protect-Log `
        $_.Exception.Message

} finally {

    $timer.Stop()

    $summary = [ordered]@{
        phase = $Phase
        status = $overall
        started_at = $started.ToString("o")
        finished_at = (Get-Date).ToString("o")
        elapsed_seconds = [math]::Round(
            $timer.Elapsed.TotalSeconds, 3
        )
        base_commit = $baseCommit
        expected_tests = $ExpectedTests
        executed_tests = $testCount
        regression_passed = $testPassed
        source_unchanged = $sourceUnchanged
        checks = $results
        error = $errorMessage
    }

    Write-Utf8 $summaryPath (
        ConvertTo-Json `
            -InputObject $summary `
            -Depth 8
    )
}

Write-Host ""
Write-Host "=== VERIFICATION SUMMARY ==="

Get-Content $summaryPath -Encoding UTF8

if ($overall -eq "PASS") {

    Write-Host "VERIFICATION PASSED" `
        -ForegroundColor Green

    exit 0

} else {

    Write-Host "VERIFICATION FAILED" `
        -ForegroundColor Red

    exit 1
}
