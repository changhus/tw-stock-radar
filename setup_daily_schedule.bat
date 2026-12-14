@echo off
chcp 65001 >nul
cd /d "%~dp0"
set TASK_NAME=TW_Stock_Radar_Daily
set TARGET_BAT=%~dp0run_scheduled_task.bat
echo 即將建立 Windows 每日盤後自動排程：週一至週五 17:17（三大法人 17:00 更新後）
echo 任務名稱：%TASK_NAME%
echo 執行檔案：%TARGET_BAT%
echo.
schtasks /Create /TN "%TASK_NAME%" /TR "\"%TARGET_BAT%\"" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 17:17 /F
if %ERRORLEVEL% EQU 0 (
  echo.
  echo [成功] 已建立排程！每個交易日 17:17（三大法人 17:00 公布後）將自動執行並寫入 outputs\logs\scheduler.log
  echo 查詢狀態：schtasks /Query /TN "%TASK_NAME%"
) else (
  echo.
  echo [失敗] 排程建立失敗，請嘗試對本檔案按右鍵「以系統管理員身分執行」。
)
echo.
pause
