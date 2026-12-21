@echo off
title Informe de KPIs de gestiones diarias - 127.0.0.1:5003
cd /d "%~dp0"
echo Informe de KPIs de gestiones diarias con esta ventana a la vista, para ver el detalle.
echo Para abrirlo sin ventana, usa Abrir_Informe_KPIs.vbs.
echo Esta ventana se cierra sola al cerrar el informe en el navegador.
echo.
python -c "import flask" 2>nul
if errorlevel 1 (
    echo Falta flask: se instala una sola vez...
    python -m pip install flask
)
python app_informe_kpis.py
if errorlevel 1 pause
