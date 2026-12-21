@echo off
title Evaluacion por Rango - 127.0.0.1:5005
cd /d "%~dp0"
echo Evaluacion por Rango con esta ventana a la vista, para ver el detalle si algo falla.
echo Para abrirla sin ventana, usa "Abrir Evaluacion por Rango.vbs".
echo Esta ventana se cierra sola unos segundos despues de cerrar la pagina en el navegador.
echo.
python -c "import flask, pymysql, pandas" 2>nul
if errorlevel 1 (
    echo Faltan paquetes de Python: se instalan una sola vez...
    python -m pip install flask pymysql pandas
)
python servidor_evaluacion.py --abrir
if errorlevel 1 pause
