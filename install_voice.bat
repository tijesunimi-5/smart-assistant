@echo off
title Install Offline Voice Transcription (Whisper)
cd /d "%~dp0"
echo Installing offline voice transcription (faster-whisper)...
echo This handles WhatsApp .ogg/.opus/.m4a/.mp3/.wav voice notes completely offline.
echo.
".venv\Scripts\pip.exe" install --default-timeout=180 --retries=15 faster-whisper
echo.
echo Done! You can close this window and use voice notes in Home Helper.
pause
