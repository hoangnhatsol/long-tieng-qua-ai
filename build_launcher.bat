@echo off
chcp 65001 >nul
setlocal
set "APP_DIR=%~dp0"
set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if not exist "%CSC%" (
    echo [LOI] Khong tim thay trinh bien dich C# .NET Framework 4.x: %CSC%
    exit /b 1
)

if exist "%APP_DIR%assets\app_icon.ico" (
    "%CSC%" /nologo /target:winexe /optimize+ /win32icon:"%APP_DIR%assets\app_icon.ico" /out:"%APP_DIR%F5-TTS-Desktop.exe" "%APP_DIR%launcher_src\Launcher.cs"
) else (
    "%CSC%" /nologo /target:winexe /optimize+ /out:"%APP_DIR%F5-TTS-Desktop.exe" "%APP_DIR%launcher_src\Launcher.cs"
)

if %errorlevel% equ 0 (
    echo [OK] Da tao "%APP_DIR%F5-TTS-Desktop.exe"
) else (
    echo [LOI] Bien dich launcher that bai!
)
