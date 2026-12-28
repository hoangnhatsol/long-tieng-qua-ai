@echo off
title Thu am va long tieng AI
setlocal

set "APP_DIR=%~dp0"
set "PYW_EXE="

if exist "%APP_DIR%python\pythonw.exe" (
    set "PYW_EXE=%APP_DIR%python\pythonw.exe"
    set "PATH=%APP_DIR%bin;%APP_DIR%python;%PATH%"
    set "PYTHONNOUSERSITE=1"
    set "HF_HUB_OFFLINE=1"
) else if exist "%APP_DIR%.venv\Scripts\pythonw.exe" (
    set "PYW_EXE=%APP_DIR%.venv\Scripts\pythonw.exe"
    set "PATH=%APP_DIR%bin;%APP_DIR%.venv\Scripts;%PATH%"
) else (
    echo [LOI] Khong tim thay python\pythonw.exe hoac .venv\Scripts\pythonw.exe.
    echo Hay kiem tra goi Portable hoac cai dat .venv theo huong dan trong README.md!
    pause >nul
    exit /b 1
)

set "PYTHONUTF8=1"
set "HF_HOME=%APP_DIR%cache"

cd /d "%APP_DIR%"
start "" "%PYW_EXE%" "%APP_DIR%app_desktop.py"
exit /b 0
