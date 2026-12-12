$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project virtualenv Python was not found: $Python. Create .venv and install requirements first."
}

$LogDirectory = Join-Path $env:LOCALAPPDATA "AINewsCollector\logs"
New-Item -ItemType Directory -Path $LogDirectory -Force | Out-Null
$LogFile = Join-Path $LogDirectory ("collection-{0}.log" -f (Get-Date -Format "yyyyMMdd"))

$StartedAt = Get-Date
"[$($StartedAt.ToString('o'))] Starting collection." | Add-Content -LiteralPath $LogFile -Encoding UTF8

Push-Location $ProjectRoot
try {
    $Output = & $Python "main.py" 2>&1
    $ExitCode = $LASTEXITCODE
    if ($null -ne $Output) {
        $Output | Out-String | Add-Content -LiteralPath $LogFile -Encoding UTF8
    }
    "[$((Get-Date).ToString('o'))] Finished with exit code $ExitCode." |
        Add-Content -LiteralPath $LogFile -Encoding UTF8
    exit $ExitCode
}
catch {
    "[$((Get-Date).ToString('o'))] Runner error: $($_.Exception.Message)" |
        Add-Content -LiteralPath $LogFile -Encoding UTF8
    exit 1
}
finally {
    Pop-Location
}
