@echo off
chcp 65001 >nul
title F5-TTS Tieng Viet Portable (100%% Offline)
setlocal

set "APP_DIR=%~dp0"
set "PATH=%APP_DIR%bin;%APP_DIR%python;%PATH%"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "HF_HUB_OFFLINE=1"
set "HF_HOME=%APP_DIR%cache"

cd /d "%APP_DIR%"

if not exist "%APP_DIR%python\python.exe" (
    echo [LOI] Khong tim thay "%APP_DIR%python\python.exe".
    echo Hay kiem tra ban da copy day du thu muc chua!
    pause >nul
    exit /b 1
)

echo ==============================================================
echo   F5-TTS TIENG VIET PORTABLE - NHAN BAN GIONG NOI AI OFFLINE
echo ==============================================================
echo   Dang khoi dong... Trinh duyet se tu mo tai:
echo   http://127.0.0.1:7860
echo   (Giu cua so nay mo trong luc su dung. Tat cua so nay de dung)
echo ==============================================================
echo.

"%APP_DIR%python\python.exe" "%APP_DIR%app_vi.py"

echo.
echo [Thong bao] Chuong trinh da dung. Nhan phim bat ky de dong...
pause >nul
