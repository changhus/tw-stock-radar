@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONPATH=src
python -u -m radar.web_server
echo.
pause
