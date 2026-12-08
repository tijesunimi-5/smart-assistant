@echo off
title Download AI Model (qwen2.5:3b) for Home Helper
echo Downloading qwen2.5:3b (~1.9 GB) into Ollama...
echo If your Wi-Fi drops, this script will automatically retry and resume where it left off!
echo.

set OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe
if not exist "%OLLAMA%" set OLLAMA=ollama

:retry
"%OLLAMA%" pull qwen2.5:3b
if errorlevel 1 (
    echo.
    echo Connection dropped - waiting 5 seconds and resuming download...
    timeout /t 5 /nobreak >nul
    goto retry
)

echo.
echo ============================================================
echo   DONE! qwen2.5:3b is ready. You can now use AI in Home Helper!
echo ============================================================
pause
