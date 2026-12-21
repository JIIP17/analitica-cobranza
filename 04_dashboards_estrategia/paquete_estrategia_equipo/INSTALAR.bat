@echo off
setlocal
title Instalar - Estrategia diaria del equipo
color 0A
cd /d "%~dp0"
echo ========================================================
echo   INSTALAR / ACTUALIZAR - ESTRATEGIA DIARIA DEL EQUIPO
echo ========================================================
echo Carpeta del codigo: %CD%
echo.

:: 1) Python 3.13 o 3.12 (3.14 o mas nuevo NO: pandas 2.3.3 no se instala)
set "PY="
py -3.13 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=py -3.13"
if not defined PY (
  py -3.12 -c "import sys" >nul 2>&1
  if not errorlevel 1 set "PY=py -3.12"
)
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3,12),(3,13)) else 1)" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo [ERROR] No encontre Python 3.13 ni 3.12.
  echo         Instalalo con:  py install 3.13
  echo         o desde python.org ^(version 3.13^) y vuelve a abrir INSTALAR.bat.
  goto :fin_error
)
echo [OK] Python: %PY%

:: 2) Entorno .venv (si ya existe con otra version, se avisa)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3,12),(3,13)) else 1)" >nul 2>&1
  if errorlevel 1 (
    echo [ERROR] La carpeta .venv es de otra version de Python. Borra la carpeta .venv y vuelve a correr.
    goto :fin_error
  )
  echo [OK] Entorno .venv ya existe
) else (
  echo Creando el entorno .venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :fin_error
)

:: 3) Librerias (pandas 2.3.3 fijo)
echo Instalando librerias (la primera vez tarda unos minutos) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
if errorlevel 1 (
  echo [ERROR] Fallo la instalacion de librerias. Revisa tu internet y vuelve a correr.
  goto :fin_error
)
echo [OK] Librerias instaladas

:: 4) Carpetas en C:, .env, revision y accesos directos
".venv\Scripts\python.exe" -X utf8 preparar_equipo.py
echo.
pause
exit /b 0

:fin_error
echo.
pause
exit /b 1
