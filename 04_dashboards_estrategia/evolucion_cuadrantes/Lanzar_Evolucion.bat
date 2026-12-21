@echo off
title Evolucion de pagos por cuadrante - 127.0.0.1:5004
cd /d "%~dp0"
echo Evolucion de pagos por cuadrante con esta ventana a la vista, para ver el detalle.
echo Para abrirlo sin ventana, usa Abrir_Evolucion.vbs.
echo Esta ventana se cierra sola al cerrar el informe en el navegador.
echo.
python -c "import flask" 2>nul
if errorlevel 1 (
    echo Falta flask: se instala una sola vez...
    python -m pip install flask
)
python app_evolucion.py
if errorlevel 1 pause
