@echo off
setlocal EnableExtensions
title Cai dat tu dong - Thu am va long tieng AI

set "APP_DIR=%~dp0"
set "VENV_DIR=%APP_DIR%.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "PYTHONUTF8=1"

if exist "%APP_DIR%python\python.exe" (
    echo [THONG BAO] Thu muc nay da la ban Portable day du - co san thu muc python\.
    echo Ban khong can chay Cai-Dat-Tu-Dong.bat - hay bam dup "Thu am va long tieng AI.exe" de dung ngay!
    pause
    exit /b 0
)

echo ==============================================================
echo   CAI DAT TU DONG - THU AM VA LONG TIENG AI
echo ==============================================================
echo   Script nay se tu dong:
echo     1. Kiem tra Python 3.10, Git, FFmpeg
echo     2. Tao moi truong ao .venv
echo     3. Cai PyTorch (tu nhan GPU NVIDIA hoac CPU) va thu vien
echo     4. Tai model tieng Viet ViVoice 6000h + Vocos (~1.4 GB)
echo     5. Tao file chay "Thu am va long tieng AI.exe" co icon rieng
echo ==============================================================
echo.

REM --- 1. Tim Python 3.10 ---
set "SYS_PY="
where py >nul 2>&1
if not errorlevel 1 (
    py -3.10 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "SYS_PY=py -3.10"
)
if not defined SYS_PY (
    python -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,10) else 1)" >nul 2>&1
    if not errorlevel 1 set "SYS_PY=python"
)
if not defined SYS_PY (
    if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
        set "SYS_PY=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    )
)
if not defined SYS_PY (
    echo [1/5] Chua thay Python 3.10. Dang thu cai bang winget...
    where winget >nul 2>&1
    if errorlevel 1 (
        echo [LOI] May chua co winget. Hay cai Python 3.10 64-bit thu cong:
        echo   https://www.python.org/downloads/release/python-31011/
        echo   Nho tick "Add python.exe to PATH" roi chay lai file nay!
        pause
        exit /b 1
    )
    winget install -e --id Python.Python.3.10 --accept-source-agreements --accept-package-agreements
    if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
        set "SYS_PY=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    ) else (
        echo [THONG BAO] Da cai xong Python 3.10. Hay dong cua so nay va bam dup Cai-Dat-Tu-Dong.bat lan nua!
        pause
        exit /b 0
    )
)
echo [OK] Python 3.10: %SYS_PY%

REM --- 2. Tim Git ---
set "GIT_EXE=git"
where git >nul 2>&1
if errorlevel 1 (
    if exist "C:\Program Files\Git\cmd\git.exe" (
        set "GIT_EXE=C:\Program Files\Git\cmd\git.exe"
    ) else (
        echo [2/5] Chua thay Git. Dang thu cai bang winget...
        where winget >nul 2>&1
        if errorlevel 1 (
            echo [LOI] Hay cai Git thu cong tai: https://git-scm.com/download/win
            pause
            exit /b 1
        )
        winget install -e --id Git.Git --accept-source-agreements --accept-package-agreements
        if exist "C:\Program Files\Git\cmd\git.exe" (
            set "GIT_EXE=C:\Program Files\Git\cmd\git.exe"
        ) else (
            echo [THONG BAO] Da cai xong Git. Hay dong cua so nay va bam dup Cai-Dat-Tu-Dong.bat lan nua!
            pause
            exit /b 0
        )
    )
)
echo [OK] Git san sang.

REM --- 3. Kiem tra FFmpeg ---
where ffmpeg >nul 2>&1
if errorlevel 1 (
    if not exist "%APP_DIR%bin\ffmpeg.exe" (
        echo [3/5] Chua thay FFmpeg. Dang thu cai bang winget...
        where winget >nul 2>&1
        if not errorlevel 1 (
            winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
        ) else (
            echo [CANH BAO] Chua co FFmpeg. App van doc duoc .wav nhung se khong doc/xuat .mp3!
        )
    )
) else (
    echo [OK] FFmpeg san sang.
)

REM --- 4. Tao .venv va cai thu vien ---
if not exist "%VENV_PY%" (
    echo [4/5] Dang tao moi truong ao .venv...
    if "%SYS_PY%"=="py -3.10" (
        py -3.10 -m venv "%VENV_DIR%"
    ) else (
        "%SYS_PY%" -m venv "%VENV_DIR%"
    )
    if errorlevel 1 (
        echo [LOI] Khong tao duoc .venv!
        pause
        exit /b 1
    )
)

echo Dang nang cap pip...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 (
    echo [LOI] Khong nang cap duoc pip!
    pause
    exit /b 1
)

nvidia-smi -L >nul 2>&1
if not errorlevel 1 (
    echo Phat hien GPU NVIDIA - dang cai PyTorch CUDA 12.4...
    "%VENV_PY%" -m pip install torch==2.5.1+cu124 torchaudio==2.5.1+cu124 --index-url https://download.pytorch.org/whl/cu124
) else (
    echo Khong phat hien GPU NVIDIA - dang cai PyTorch CPU...
    "%VENV_PY%" -m pip install torch==2.5.1 torchaudio==2.5.1
)
if errorlevel 1 (
    echo [LOI] Cai PyTorch that bai! Kiem tra ket noi mang va dung luong o dia.
    pause
    exit /b 1
)

if not exist "%APP_DIR%_f5_src\.git" (
    echo Dang tai ma nguon F5-TTS-Vietnamese...
    "%GIT_EXE%" clone --depth 1 https://github.com/nguyenthienhy/F5-TTS-Vietnamese.git "%APP_DIR%_f5_src"
    if errorlevel 1 (
        echo [LOI] Khong clone duoc F5-TTS-Vietnamese!
        pause
        exit /b 1
    )
)

echo Dang cai goi f5-tts va cac thu vien can thiet...
"%VENV_PY%" -m pip install -e "%APP_DIR%_f5_src"
if errorlevel 1 (
    echo [LOI] Cai goi f5-tts that bai!
    pause
    exit /b 1
)
"%VENV_PY%" -m pip install -r "%APP_DIR%requirements.txt"
if errorlevel 1 (
    echo [LOI] Cai thu vien trong requirements.txt that bai!
    pause
    exit /b 1
)

REM --- 5. Tai model va tao launcher .exe ---
echo.
echo [5/5] Dang tai model tieng Viet ViVoice 6000h + Vocos (~1.4 GB)...
set "EXTRA_ARG="
choice /C YN /M "Ban co muon tai them model ViVoice 1000h ban goc (+1.35 GB) khong"
if errorlevel 2 goto SKIP_1000H
set "EXTRA_ARG=--with-1000h"
:SKIP_1000H

"%VENV_PY%" "%APP_DIR%download_models.py" %EXTRA_ARG%
if errorlevel 1 (
    echo [LOI] Tai model that bai! Ban co the chay lai file nay sau.
    pause
    exit /b 1
)

call "%APP_DIR%build_launcher.bat"

echo.
echo ==============================================================
echo   CAI DAT HOAN TAT!
echo   Tu lan sau chi can bam dup "Thu am va long tieng AI.exe"
echo   (hoac Chay-App-Desktop.bat) de su dung!
echo ==============================================================
echo.
pause
exit /b 0
