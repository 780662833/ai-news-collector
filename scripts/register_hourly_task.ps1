$ErrorActionPreference = "Stop"

$TaskName = "AINewsCollectorHourly"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$RunnerScript = Join-Path $PSScriptRoot "run_collection.ps1"
$PowerShell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"

if (-not (Test-Path -LiteralPath $RunnerScript -PathType Leaf)) {
    throw "Collection runner script was not found: $RunnerScript"
}
if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot ".venv\Scripts\python.exe") -PathType Leaf)) {
    throw "Project virtualenv is missing. Run the setup instructions before registering the task."
}

& schtasks.exe /Query /TN $TaskName *> $null
if ($LASTEXITCODE -eq 0) {
    throw "Task '$TaskName' already exists. Run scripts\unregister_hourly_task.ps1 first if you intend to replace it."
}

$StartAt = (Get-Date).Date.AddHours((Get-Date).Hour + 1)
$StartTime = $StartAt.ToString("HH:mm")
$TaskCommand = '"' + $PowerShell + '" -NoProfile -ExecutionPolicy Bypass -File "' + $RunnerScript + '"'

& schtasks.exe /Create /TN $TaskName /TR $TaskCommand /SC HOURLY /MO 1 /ST $StartTime /IT /RL LIMITED
if ($LASTEXITCODE -ne 0) {
    throw "Failed to register scheduled task '$TaskName' (exit code $LASTEXITCODE)."
}

Write-Host "Registered '$TaskName'. It starts at $StartTime and repeats every hour."
Write-Host "The task runs under the current Windows account while that account is logged on."
Write-Host "Logs: $env:LOCALAPPDATA\AINewsCollector\logs"
