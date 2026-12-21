@echo off
title Instalar requisitos - Informe de KPIs de gestiones diarias
cd /d "%~dp0"
echo Instalando los paquetes de Python que usa el informe: pandas, openpyxl, pymysql y flask...
echo.
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Hubo un error. Revisa que Python este instalado y que "python" funcione en una consola.
    echo.
    pause
    exit /b 1
)
echo.
if not exist ".env" (
    copy /y ".env.ejemplo" ".env" >nul
    echo Se creo el archivo .env: completa los datos de conexion en el Bloc de notas que se abre y guardalo.
    start "" notepad ".env"
) else (
    echo El archivo .env ya existe: no se toca.
)
echo.
echo Listo.
pause
