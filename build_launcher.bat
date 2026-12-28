@echo off
setlocal
set "APP_DIR=%~dp0"
set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
set "TMP_EXE=%APP_DIR%launcher_tmp.exe"

if not exist "%CSC%" (
    echo [LOI] Khong tim thay trinh bien dich C# .NET Framework 4.x: %CSC%
    exit /b 1
)

if exist "%APP_DIR%assets\app_icon.ico" (
    "%CSC%" /nologo /utf8output /codepage:65001 /target:winexe /optimize+ /win32icon:"%APP_DIR%assets\app_icon.ico" /out:"%TMP_EXE%" "%APP_DIR%launcher_src\Launcher.cs"
) else (
    "%CSC%" /nologo /utf8output /codepage:65001 /target:winexe /optimize+ /out:"%TMP_EXE%" "%APP_DIR%launcher_src\Launcher.cs"
)

if errorlevel 1 (
    echo [LOI] Bien dich launcher that bai!
    exit /b 1
)

powershell -NoProfile -Command "$name = 'Thu ' + [char]0x00E2 + 'm v' + [char]0x00E0 + ' l' + [char]0x1ED3 + 'ng ti' + [char]0x1EBF + 'ng AI.exe'; Move-Item -LiteralPath '%TMP_EXE%' -Destination (Join-Path '%APP_DIR%' $name) -Force; Write-Output ('[OK] Da tao ' + (Join-Path '%APP_DIR%' $name))"
exit /b %errorlevel%
