@echo off
title Export Home Helper + AI Models to USB Flash Drive
cd /d "%~dp0"

echo ====================================================================
echo   Home Helper — 1-Click Export to USB Flash Drive
echo ====================================================================
echo.
echo This will copy (~4.3 GB total with installers, 0 internet data used):
echo   1. Home Helper app + database + VHH letterhead + logo (~1 MB)
echo   2. Your 1.84 GB Ollama model (qwen2.5:3b)
echo   3. Your 480 MB offline Whisper voice model
echo   4. Your Python 3.13 + OllamaSetup (1.93 GB) + Tailscale installers
echo   5. One-click installer script for your uncle's laptop
echo.
echo Plug in your USB flash drive (at least 8 GB free), then enter
echo its drive letter below (for example: D or E or F).
echo.
set /p USBDRIVE="Enter USB drive letter (e.g. D or E): "
set "USBDRIVE=%USBDRIVE::=%"
set "USBDRIVE=%USBDRIVE:\=%"

if not exist "%USBDRIVE%:\" (
    echo.
    echo ERROR: Drive %USBDRIVE%:\ was not found. Make sure your flash drive is plugged in!
    pause
    exit /b 1
)

set "DEST=%USBDRIVE%:\HomeHelper_Transfer"
echo.
echo Exporting everything to: %DEST%
echo Please wait (copying ~2.4 GB to USB usually takes 1-3 minutes)...
echo.

mkdir "%DEST%\app" >nul 2>&1
mkdir "%DEST%\ollama_models" >nul 2>&1
mkdir "%DEST%\whisper_models" >nul 2>&1
mkdir "%DEST%\installers" >nul 2>&1

echo [1/4] Copying Home Helper app, database, letterhead, and logo...
robocopy "%~dp0." "%DEST%\app" /E /XD ".venv" ".git" "__pycache__" "uploads" /XF "*.pyc" >nul
echo       Done!

echo [2/4] Copying Ollama AI model (qwen2.5:3b ~1.84 GB)...
if exist "%USERPROFILE%\.ollama" (
    robocopy "%USERPROFILE%\.ollama" "%DEST%\ollama_models" /E /XD "logs" >nul
    echo       Done!
) else (
    echo       WARNING: %USERPROFILE%\.ollama not found!
)

echo [3/4] Copying offline Whisper voice model (~480 MB)...
if exist "%USERPROFILE%\.cache\huggingface" (
    robocopy "%USERPROFILE%\.cache\huggingface" "%DEST%\whisper_models" /E >nul
    echo       Done!
) else (
    echo       Note: Whisper cache not found yet (skipping).
)

echo [4/4] Copying installers (if present in Downloads) and setup script...
for %%F in ("%USERPROFILE%\Downloads\*ollama*.exe" "%USERPROFILE%\Downloads\*python-3*.exe" "%USERPROFILE%\Downloads\*tailscale*.exe") do (
    if exist "%%~F" (
        echo       Found installer: %%~nxF
        copy /Y "%%~F" "%DEST%\installers\" >nul
    )
)
copy /Y "%~dp0setup_on_uncles_pc.bat" "%DEST%\setup_on_uncles_pc.bat" >nul
copy /Y "%~dp0HOW_TO_MOVE_TO_OFFICE_PC.md" "%DEST%\README_TRANSFER_GUIDE.txt" >nul

echo.
echo ====================================================================
echo   EXPORT COMPLETE! Safely eject your USB drive (%USBDRIVE%:).
echo.
echo   On your uncle's laptop:
echo     1. Install Python 3.13 + Ollama (from installers\ if included)
echo     2. Open %USBDRIVE%:\HomeHelper_Transfer
echo     3. Double-click setup_on_uncles_pc.bat
echo ====================================================================
pause
