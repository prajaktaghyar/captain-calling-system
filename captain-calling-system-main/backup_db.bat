@echo off
title Waiter Calling System - Database Backup
cd /d "%~dp0"

echo Running PostgreSQL backup...
"venv\Scripts\python.exe" -m backend.backup
echo.
pause
