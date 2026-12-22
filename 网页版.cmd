@echo off
chcp 65001 >nul
setlocal
pushd "%~dp0"
if exist "指语连心.exe" (
    start "" "指语连心.exe" --web
) else (
    set "PYTHONUTF8=1"
    python -B web_start.py
    if errorlevel 1 pause
)
popd
