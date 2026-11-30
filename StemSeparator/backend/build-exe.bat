@echo off
cd /d %~dp0
echo ========================================
echo  Build StemSeparator.exe with PyInstaller
echo  NOTE: This must run on Windows.
echo  demucs + torch are large, so the exe will
echo  be big and the first run downloads the
echo  Demucs model weights.
echo ========================================
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3 from https://www.python.org/
  pause
  exit /b 1
)
echo Installing pyinstaller and demucs...
python -m pip install --upgrade pyinstaller demucs
if errorlevel 1 (
  echo pip install failed.
  pause
  exit /b 1
)
echo Building dist\StemSeparator.exe ...
python -m PyInstaller --onefile --windowed --name StemSeparator app.py
if errorlevel 1 (
  echo PyInstaller build failed.
  pause
  exit /b 1
)
echo.
echo Done: dist\StemSeparator.exe
echo ffmpeg is still needed at runtime: winget install Gyan.FFmpeg
pause
