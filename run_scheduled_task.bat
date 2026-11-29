@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "outputs\logs" mkdir "outputs\logs"
set PYTHONPATH=src
echo ===== [%date% %time%] 每日排程掃描啟動 ===== >> "outputs\logs\scheduler.log"
python -u -m radar.main --no-open >> "outputs\logs\scheduler.log" 2>&1
echo ===== [%date% %time%] 每日排程掃描結束 ===== >> "outputs\logs\scheduler.log"
