$ErrorActionPreference = "Stop"

$TaskName = "AINewsCollectorHourly"
& schtasks.exe /Query /TN $TaskName *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Task '$TaskName' does not exist; nothing to remove."
    exit 0
}

& schtasks.exe /Delete /TN $TaskName /F
if ($LASTEXITCODE -ne 0) {
    throw "Failed to remove scheduled task '$TaskName' (exit code $LASTEXITCODE)."
}

Write-Host "Removed scheduled task '$TaskName'. Existing collection logs and SQLite data were not changed."
