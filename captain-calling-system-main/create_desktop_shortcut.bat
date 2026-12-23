@echo off
setlocal
cd /d "%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$dir = (Get-Location).Path; $ws = New-Object -ComObject WScript.Shell; $desktop = [Environment]::GetFolderPath('Desktop'); $lnkPath = Join-Path $desktop 'Waiter Calling System.lnk'; $sc = $ws.CreateShortcut($lnkPath); $sc.TargetPath = Join-Path $dir 'start_server.bat'; $sc.Arguments = '--open'; $sc.WorkingDirectory = $dir; $sc.Description = 'Start Waiter Calling System server and open the portal'; $sc.Save(); Write-Host ('Shortcut created at: ' + $lnkPath)"

echo.
pause
