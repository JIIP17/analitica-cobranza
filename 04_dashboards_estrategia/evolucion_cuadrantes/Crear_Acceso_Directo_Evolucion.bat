@echo off
title Crear acceso directo - Evolucion de pagos por cuadrante
cd /d "%~dp0"
echo Creando el acceso directo "Evolucion de pagos" en esta carpeta...
echo.
python Abrir_Evolucion.pyw --crear-acceso-directo
echo.
pause
