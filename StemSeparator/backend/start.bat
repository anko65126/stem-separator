@echo off
cd /d %~dp0
echo ========================================
echo  Personal Stem Separator
echo  Starting server on http://127.0.0.1:8766/
echo  Press Ctrl+C to stop.
echo ========================================
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3 from https://www.python.org/
  pause
  exit /b 1
)
python -c "import demucs" >nul 2>nul
if errorlevel 1 (
  echo WARNING: demucs was not found. Run: pip install demucs
  echo See README.md for GPU / torch setup.
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo WARNING: ffmpeg was not found. See README.md for install steps.
)
start "" http://127.0.0.1:8766/
python server.py
pause
