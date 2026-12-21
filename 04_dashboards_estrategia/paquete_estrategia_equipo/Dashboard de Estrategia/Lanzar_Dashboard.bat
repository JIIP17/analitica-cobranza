@echo off
title Servidor Dashboard
color 0A

echo ========================================================
echo      INICIANDO EL DASHBOARD DE ESTRATEGIA 
echo ========================================================
echo.
echo ATENCION: 
echo No cierres esta ventana negra mientras estes usando
echo la pagina web. Si la cierras, el dashboard dejara
echo de funcionar.
echo.
echo Cuando termines tu jornada, simplemente dale a la "X".
echo.
echo Abriendo el navegador...
echo.
echo Si no eres JIIP, este bloque son solo jeroglificos modernos.
echo Modo Humano Normal: Puede ignorar esta seccion.
echo.
cd /d "%~dp0"
:: Abre la pagina web en tu navegador predeterminado
start "" "http://localhost:5000"

:: Enciende el servidor Python (con el .venv de INSTALAR.bat si existe)
set "PY=python"
if exist "%~dp0..\.venv\Scripts\python.exe" set "PY=%~dp0..\.venv\Scripts\python.exe"
"%PY%" app.py

pause
