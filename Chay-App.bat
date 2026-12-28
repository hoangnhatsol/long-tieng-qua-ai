@echo off
title Thu am va long tieng AI (Giao dien Web)
setlocal

set "APP_DIR=%~dp0"
set "PY_EXE="

if exist "%APP_DIR%python\python.exe" (
    set "PY_EXE=%APP_DIR%python\python.exe"
    set "PATH=%APP_DIR%bin;%APP_DIR%python;%PATH%"
    set "PYTHONNOUSERSITE=1"
    set "HF_HUB_OFFLINE=1"
) else if exist "%APP_DIR%.venv\Scripts\python.exe" (
    set "PY_EXE=%APP_DIR%.venv\Scripts\python.exe"
    set "PATH=%APP_DIR%bin;%APP_DIR%.venv\Scripts;%PATH%"
) else (
    echo [LOI] Khong tim thay python\python.exe hoac .venv\Scripts\python.exe.
    echo Hay kiem tra goi Portable hoac cai dat .venv theo huong dan trong README.md!
    pause >nul
    exit /b 1
)

set "PYTHONUTF8=1"
set "HF_HOME=%APP_DIR%cache"

cd /d "%APP_DIR%"

echo ==============================================================
echo   THU AM VA LONG TIENG AI (GIAO DIEN WEB GRADIO)
echo ==============================================================
echo   Dang khoi dong... Trinh duyet se tu mo tai:
echo   http://127.0.0.1:7860
echo   (Giu cua so nay mo trong luc su dung. Tat cua so nay de dung)
echo ==============================================================
echo.

"%PY_EXE%" "%APP_DIR%app_vi.py"

echo.
echo [Thong bao] Chuong trinh da dung. Nhan phim bat ky de dong...
pause >nul
