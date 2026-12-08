@echo off
title Allow Home Helper on Orphanage Wi-Fi (Port 8000)
echo Opening Windows Firewall TCP Port 8000 for phones on local Wi-Fi...
echo (If you see "Access is denied", right-click this file and click "Run as administrator".)
echo.
netsh advfirewall firewall delete rule name="Home Helper Orphanage App" >nul 2>&1
netsh advfirewall firewall add rule name="Home Helper Orphanage App" dir=in action=allow protocol=TCP localport=8000
echo.
pause
