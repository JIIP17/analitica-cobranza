@echo off
title Evaluacion por Prioridad - 127.0.0.1:5006
cd /d "%~dp0"
echo Evaluacion por Prioridad (Cartera_C 19) con esta ventana a la vista, para ver el detalle si algo falla.
echo Para abrirla sin ventana, usa "Abrir Evaluacion por Prioridad.vbs".
echo Esta ventana se cierra sola unos segundos despues de cerrar la pagina en el navegador.
echo.
python -c "import flask, pymysql, pandas, numpy" 2>nul
if errorlevel 1 (
    echo Faltan paquetes de Python: se instalan una sola vez...
    python -m pip install flask pymysql pandas numpy
)
python servidor_evaluacion_prioridad.py --abrir
if errorlevel 1 pause
