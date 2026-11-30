@echo off
title StemSeparator - First-run Setup
cd /d %~dp0
echo ========================================
echo  StemSeparator - First-run Setup
echo ========================================
echo  This downloads a portable runtime INTO this folder:
echo    - Portable Python + Demucs + PyTorch (CPU)
echo    - ffmpeg
echo  Internet is required (first run only).
echo  Total download is several hundred MB - it can take a while.
echo  No administrator rights are needed, and nothing is
echo  installed system-wide. Progress is logged to
echo  backend\runtime\setup.log.
echo ========================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0backend\setup-runtime.ps1"
if errorlevel 1 (
  echo.
  echo Setup FAILED. See backend\runtime\setup.log for details.
  echo Fix the problem ^(e.g. internet connection^) and run setup.bat again.
  pause
  exit /b 1
)
echo.
echo Setup finished successfully.
pause
