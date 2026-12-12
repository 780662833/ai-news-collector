# Windows hourly collection task

## Purpose

Run the existing S3 collection command once per hour using the project's local virtual environment. This stage only automates collection; it does not generate reports, crawl article bodies, or publish content.

## Prerequisites

- Windows 10/11 with the built-in Task Scheduler command (schtasks.exe).
- A working project virtual environment at .venv\Scripts\python.exe.
- Dependencies installed with python -m pip install -r requirements.txt.
- A successful manual run of python main.py.

## Register

From the repository root in PowerShell:

    Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
    .\scripts\register_hourly_task.ps1

The task is named AINewsCollectorHourly. It starts at the next whole hour and repeats every hour. It runs as the current Windows account, only while that account is logged on, with limited privileges. Registration does not request or store a password and does not require administrator elevation.

The registration script refuses to overwrite an existing task with the same name.

## Verify and run once manually

    schtasks.exe /Query /TN AINewsCollectorHourly /V /FO LIST
    schtasks.exe /Run /TN AINewsCollectorHourly

The scheduled wrapper invokes the project's virtualenv Python to run main.py from the repository root. It does not depend on the Task Scheduler working directory.

## Logs

Standard output and errors are appended to daily log files under:

    %LOCALAPPDATA%\AINewsCollector\logs\

A non-zero exit code from main.py is returned by the wrapper and recorded in the log.

## Remove

From the repository root:

    .\scripts\unregister_hourly_task.ps1

Removing the task does not delete the SQLite database or existing log files.

## Operational notes

- The Windows account must be logged on when a scheduled run is due.
- The computer must be awake and connected to the network. Missed runs are not replayed automatically.
- If a run takes longer than an hour, verify the Task Scheduler instance policy before relying on the schedule; this implementation does not add a separate application-level lock.
- Confirm the task's Last Run Result and inspect the daily log after the first scheduled run.
