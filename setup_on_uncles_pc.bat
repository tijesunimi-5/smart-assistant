@echo off
title Install Home Helper on This PC (From USB Transfer)
cd /d "%~dp0"

echo ====================================================================
echo   Home Helper — 1-Click Setup From USB Flash Drive
echo ====================================================================
echo.
echo This will install Home Helper cleanly to C:\HomeHelper and restore
echo your pre-downloaded Ollama (qwen2.5:3b) + Whisper voice models
echo so you do NOT have to re-download gigabytes of models!
echo.

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed yet on this laptop!
    echo Please install Python 3.13 first (check "Add python.exe to PATH"),
    echo then double-click this script again.
    if exist "%~dp0installers" explorer "%~dp0installers"
    pause
    exit /b 1
)

set "APPDIR=C:\HomeHelper"
mkdir "%APPDIR%" >nul 2>&1

echo [1/5] Copying Home Helper app + database + letterhead to %APPDIR%...
robocopy "%~dp0app" "%APPDIR%" /E >nul
echo       Done!

echo [2/5] Restoring pre-downloaded Ollama qwen2.5:3b model (~1.84 GB)...
if exist "%~dp0ollama_models" (
    mkdir "%USERPROFILE%\.ollama" >nul 2>&1
    robocopy "%~dp0ollama_models" "%USERPROFILE%\.ollama" /E >nul
    echo       Done! (Saved 1.84 GB of data!)
) else (
    echo       Skipped (ollama_models folder not found on USB).
)

echo [3/5] Restoring pre-downloaded offline Whisper voice model (~480 MB)...
if exist "%~dp0whisper_models" (
    mkdir "%USERPROFILE%\.cache\huggingface" >nul 2>&1
    robocopy "%~dp0whisper_models" "%USERPROFILE%\.cache\huggingface" /E >nul
    echo       Done! (Saved 480 MB of data!)
) else (
    echo       Skipped (whisper_models folder not found on USB).
)

echo [4/5] Setting up Python virtual environment and lightweight packages...
cd /d "%APPDIR%"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
)
".venv\Scripts\pip.exe" install --default-timeout=180 --retries=15 -r requirements.txt
if errorlevel 1 (
    echo.
    echo WARNING: Package installation had a network hiccup.
    echo Re-run this script when internet is steady (your models are already saved!).
    pause
    exit /b 1
)

echo [5/5] Creating Desktop shortcut and enabling silent auto-start on boot...
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $d = [Environment]::GetFolderPath('Desktop'); $s = $ws.CreateShortcut($d + '\Home Helper.lnk'); $s.TargetPath = '%APPDIR%\start.bat'; $s.WorkingDirectory = '%APPDIR%'; $s.Save()"
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $st = $env:APPDATA + '\Microsoft\Windows\Start Menu\Programs\Startup\HomeHelperAutoStart.lnk'; $s = $ws.CreateShortcut($st); $s.TargetPath = 'wscript.exe'; $s.Arguments = '\"%APPDIR%\run_silent.vbs\"'; $s.WorkingDirectory = '%APPDIR%'; $s.Save()"

echo.
echo ====================================================================
echo   ALL DONE! Home Helper is installed at C:\HomeHelper!
echo   - Desktop shortcut "Home Helper" created.
echo   - Silent Auto-Start on Windows boot ENABLED.
echo.
echo   Next steps:
echo     1. Make sure Ollama is installed (check installers\ folder).
echo     2. Right-click C:\HomeHelper\allow_phone_wifi.bat -> Run as Admin.
echo     3. Optional: Install Tailscale & run:
echo          tailscale serve --bg http://localhost:8000
echo ====================================================================
pause
