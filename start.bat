@echo off
title Home Helper - Orphanage AI Assistant
cd /d "%~dp0"
echo Starting Home Helper...
echo Keep this window open while using the app.
echo.
start "" http://localhost:8000
".venv\Scripts\python.exe" app.py
pause
