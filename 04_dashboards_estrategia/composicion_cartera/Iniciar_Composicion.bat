@echo off
title Composicion de cartera y estrategia - EMPRESA
cd /d "%~dp0"
echo ========================================================
echo      COMPOSICION DE CARTERA Y ESTRATEGIA
echo ========================================================
echo.
echo No cierres esta ventana mientras uses la pagina.
echo Se abre en el navegador: http://127.0.0.1:5002
echo Si hay una carpeta del dia nueva, arma las bases solo
echo (Cartera_C tarda un poco; la pagina avisa cuando termina).
echo.
start "" cmd /c "timeout /t 3 /nobreak >/dev/null & start http://127.0.0.1:5002"
python app.py
pause
