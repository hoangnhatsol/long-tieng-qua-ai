@echo off
chcp 65001 >nul
title F5-TTS Tieng Viet Desktop
setlocal

set "APP_DIR=%~dp0"
set "PATH=%APP_DIR%bin;%APP_DIR%python;%PATH%"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "HF_HUB_OFFLINE=1"
set "HF_HOME=%APP_DIR%cache"

if not exist "%APP_DIR%python\pythonw.exe" (
    echo [LOI] Khong tim thay "%APP_DIR%python\pythonw.exe".
    echo Hay kiem tra ban da copy day du thu muc chua!
    pause >nul
    exit /b 1
)

cd /d "%APP_DIR%"
start "" "%APP_DIR%python\pythonw.exe" "%APP_DIR%app_desktop.py"
exit /b 0
