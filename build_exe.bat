@echo off
setlocal
cd /d "%~dp0"
title Build Panelless.exe

echo ==================================================
echo  Building Panelless.exe and Panelless-Setup.exe
echo  Requires Python 3.9+ and Inno Setup 6
echo ==================================================
echo.

if not exist panelless.py (
    echo ERROR: panelless.py was not found in this folder.
    pause
    exit /b 1
)

where py >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python was not found. Install it from https://www.python.org/downloads/
    echo        and tick "Add python.exe to PATH" in the installer.
    pause
    exit /b 1
)

set "ISCC="
for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do set "ISCC=%%I"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo ERROR: Inno Setup 6 was not found. Install it from https://jrsoftware.org/isinfo.php
    echo        Then run this build script again.
    pause
    exit /b 1
)

echo [1/3] Installing build tools...
py -m pip install --upgrade pip
py -m pip install --upgrade pyinstaller -r requirements.txt
if errorlevel 1 goto :fail

echo Checking the embedded license verification key...
py -c "from license_public_key import PUBLIC_KEY_B64; raise SystemExit(0 if PUBLIC_KEY_B64 else 1)"
if errorlevel 1 (
    echo ERROR: Licensing is not configured. Run license_admin.py init, then rebuild.
    pause
    exit /b 1
)

echo.
echo [2/3] Building the exe (1-3 minutes)...
py -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name Panelless ^
    --collect-submodules paramiko ^
    --collect-all imageio_ffmpeg ^
    panelless.py
if errorlevel 1 goto :fail

echo.
echo [3/3] Building the Windows installer...
call "%ISCC%" Panelless.iss
if errorlevel 1 goto :fail

echo.
echo Done!
echo.
echo   Portable app:  %~dp0dist\Panelless.exe
echo   Installer:     %~dp0dist\Panelless-Setup.exe
echo.
start "" "%~dp0dist"
pause
exit /b 0

:fail
echo.
echo BUILD FAILED. Scroll up to see the error and report it as a GitHub issue.
pause
exit /b 1
