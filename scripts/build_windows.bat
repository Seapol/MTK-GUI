@echo off
REM ============================================================
REM MTK GUI - Windows build script
REM Run from the project root:  scripts\build_windows.bat
REM Output: dist\MTK_GUI\MTK_GUI.exe   (config folder bundled)
REM         dist\MTK_GUI\examples\    (the two shipped plans + sample output)
REM         dist\MTK_GUI_win64.zip     (ready-to-copy package)
REM ============================================================
cd /d "%~dp0\.."

if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Creating virtual environment ".venv" ...
    py -3 -m venv .venv
    if errorlevel 1 (
        echo Failed to create the virtual environment. Install Python 3.9+ first.
        pause
        exit /b 1
    )
)

echo [2/5] Installing dependencies ...
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\pip install -r requirements.txt

echo [3/5] Building with PyInstaller (spec bundles the config folder) ...
.venv\Scripts\pyinstaller --noconfirm MTK_GUI_windows.spec
if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo [4/5] Staging examples beside the exe ...
if exist "dist\MTK_GUI\examples" rmdir /s /q "dist\MTK_GUI\examples"
xcopy "examples" "dist\MTK_GUI\examples" /E /I /Y /Q >nul
if errorlevel 1 (
    echo Failed to stage examples.
    pause
    exit /b 1
)

echo [5/5] Packing distributable zip ...
powershell -NoProfile -Command "Compress-Archive -Path 'dist\MTK_GUI' -DestinationPath 'dist\MTK_GUI_win64.zip' -Force"

echo.
echo Build complete:
echo   dist\MTK_GUI\MTK_GUI.exe      (run MTK_GUI.exe from this folder)
echo   dist\MTK_GUI\examples\        (open one of these plans to see a real run)
echo   dist\MTK_GUI_win64.zip        (copy this to the test station)
pause
