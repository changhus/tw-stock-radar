@echo off
chcp 65001 >nul
set TASK_NAME=TW_Stock_Radar_Daily
schtasks /Delete /TN "%TASK_NAME%" /F
echo.
pause
