@echo off
title Enable Home Helper Auto-Start on Windows Boot
cd /d "%~dp0"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET=%~dp0run_silent.vbs"
set "SHORTCUT=%STARTUP%\HomeHelperAutoStart.lnk"

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT%'); $s.TargetPath = 'wscript.exe'; $s.Arguments = '\"%TARGET%\"'; $s.WorkingDirectory = '%~dp0'; $s.Save()"

echo.
echo ====================================================================
echo   AUTO-START ENABLED!
echo   Whenever this computer turns on, Home Helper will start silently
echo   in the background (no black windows) - your uncle never has to
echo   touch the computer!
echo ====================================================================
pause
