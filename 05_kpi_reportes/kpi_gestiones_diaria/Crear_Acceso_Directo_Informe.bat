@echo off
title Crear acceso directo - Informe de KPIs de gestiones diarias
cd /d "%~dp0"
echo Creando el acceso directo "Informe de KPIs" en esta carpeta...
echo.
python Abrir_Informe_KPIs.pyw --crear-acceso-directo
echo.
pause
