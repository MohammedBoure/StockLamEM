@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ========================================================
echo   StockLam - One-Click Build & LAN Auto-Update Publisher
echo ========================================================
echo.

set /p NOTES="Release notes (press Enter to skip): "
if "%NOTES%"=="" set NOTES=Mise a jour StockLam

echo.
echo [1/2] Rebuilding StockLam.exe + _internal and packaging update ZIP...
".\venv\Scripts\python.exe" tools\release_builder.py --brand stocklam --bump-build --rebuild --notes "%NOTES%" --notify
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Build/publish failed! Check the message above.
    pause
    exit /b 1
)

echo.
echo [2/2] Done! Clients (192.168.2.2, 192.168.2.3) have been notified automatically.
echo       Update archive saved inside: %CD%\updates\
echo ========================================================
pause
