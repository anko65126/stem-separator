@echo off
cd /d %~dp0
echo ========================================
echo  Personal Stem Separator
echo  Starting server on http://127.0.0.1:8766/
echo  Press Ctrl+C to stop.
echo ========================================
rem --- Python selection: portable runtime first, system Python second.
set "PY="
if exist "%~dp0runtime\python\python.exe" set "PY=%~dp0runtime\python\python.exe"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo No Python runtime found - starting first-run setup...
  call "%~dp0..\setup.bat"
  cd /d %~dp0
  if exist "%~dp0runtime\python\python.exe" set "PY=%~dp0runtime\python\python.exe"
)
if not defined PY (
  echo Python was not found and the auto setup did not complete.
  echo Run setup.bat in the StemSeparator folder, or install Python 3
  echo from https://www.python.org/ - tick "Add python.exe to PATH".
  pause
  exit /b 1
)
rem --- Prefer the bundled portable ffmpeg over a system one.
if exist "%~dp0runtime\ffmpeg\ffmpeg.exe" set "PATH=%~dp0runtime\ffmpeg;%PATH%"
"%PY%" -c "import demucs" >nul 2>nul
if errorlevel 1 (
  echo WARNING: demucs was not found for this Python.
  echo Run setup.bat in the StemSeparator folder ^(auto setup^),
  echo or install manually: pip install demucs
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo WARNING: ffmpeg was not found. Run setup.bat ^(auto setup^)
  echo or install manually: winget install Gyan.FFmpeg
)
start "" http://127.0.0.1:8766/
"%PY%" server.py
pause
