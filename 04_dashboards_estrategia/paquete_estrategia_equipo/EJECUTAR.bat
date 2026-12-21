@echo off
title Estrategia diaria del equipo
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero haz doble clic en INSTALAR.bat
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 run_pipeline.py
echo.
pause
