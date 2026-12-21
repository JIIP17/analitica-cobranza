@echo off
title Actualizar bases de Composicion - EMPRESA
cd /d "%~dp0"
echo Arma de nuevo las bases de todas las carteras (lee la carpeta del dia y consulta la BD).
echo.
python composicion_datos.py --forzar
echo.
pause
