@echo off
cd /d %~dp0
echo ========================================
echo  Stem Separator - Windows App
echo  Default mode: 2-stem MP3 + .exo for AviUtl
echo ========================================
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3 from https://www.python.org/
  echo Check "Add python.exe to PATH" during setup.
  pause
  exit /b 1
)
python -c "import demucs" >nul 2>nul
if errorlevel 1 (
  echo WARNING: demucs was not found. Run: pip install demucs
  echo For GPU setup see README.md first.
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo WARNING: ffmpeg was not found. Run: winget install Gyan.FFmpeg
)
python app.py
pause
