@echo off
title Dashboard del Predictivo - EMPRESA
cd /d "%~dp0"
echo ========================================================
echo      DASHBOARD DEL PREDICTIVO
echo ========================================================
echo.
echo No cierres esta ventana mientras uses el dashboard.
echo Se abre en el navegador: http://127.0.0.1:5001
echo.
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:5001"
python app.py
pause
