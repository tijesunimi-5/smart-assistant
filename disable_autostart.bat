@echo off
set "SHORTCUT=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\HomeHelperAutoStart.lnk"
if exist "%SHORTCUT%" (
    del "%SHORTCUT%"
    echo Auto-start disabled cleanly.
) else (
    echo Auto-start was not enabled.
)
pause
