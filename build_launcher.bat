@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if not exist "%CSC%" (
    echo [LOI] Khong tim thay trinh bien dich C# .NET Framework 4.x: %CSC%
    exit /b 1
)

set "OUT_EXE=%APP_DIR%Thu âm và lồng tiếng AI.exe"

if exist "%APP_DIR%assets\app_icon.ico" (
    "%CSC%" /nologo /utf8output /codepage:65001 /target:winexe /optimize+ /win32icon:"%APP_DIR%assets\app_icon.ico" /out:"%OUT_EXE%" "%APP_DIR%launcher_src\Launcher.cs"
) else (
    "%CSC%" /nologo /utf8output /codepage:65001 /target:winexe /optimize+ /out:"%OUT_EXE%" "%APP_DIR%launcher_src\Launcher.cs"
)

if %errorlevel% equ 0 (
    echo [OK] Da tao "%OUT_EXE%"
) else (
    echo [LOI] Bien dich launcher that bai!
)
