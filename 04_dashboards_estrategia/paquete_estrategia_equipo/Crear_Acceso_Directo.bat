@echo off
setlocal
title Crear acceso directo - Control Strategy - GO
color 0A

echo ========================================================
echo   CREANDO ACCESO DIRECTO "Control Strategy - GO" EN EL ESCRITORIO
echo ========================================================
echo.

:: Rutas relativas a esta carpeta, asi funciona donde sea que se descomprima
set "DASH_DIR=%~dp0Dashboard de Estrategia"
set "TARGET=%DASH_DIR%\Lanzar_Dashboard.bat"
set "ICON=%DASH_DIR%\static\GO.ico"

if exist "%TARGET%" goto :target_ok
echo ERROR: No se encontro "%TARGET%"
echo Ejecuta este archivo desde su carpeta, sin moverlo.
echo.
pause
exit /b 1
:target_ok

:: El icono vive en static\ (es el mismo que usa la pestana del navegador).
:: Respaldo: versiones anteriores lo dejaban suelto en la carpeta del dashboard.
if exist "%ICON%" goto :icono_ok
set "ICON=%DASH_DIR%\GO.ico"
if exist "%ICON%" goto :icono_ok
echo AVISO: No se encontro "static\GO.ico". Se usara el icono por defecto.
set "ICON="
:icono_ok

:: GetFolderPath('Desktop') respeta el escritorio movido a OneDrive.
:: Se borra el .lnk anterior antes de crearlo: si solo se sobrescribe, Windows
:: suele seguir mostrando el icono viejo (o el de un .bat) que tenia en cache.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$desk = [Environment]::GetFolderPath('Desktop');" ^
  "$old  = Join-Path $desk 'Analistazzz.lnk';" ^
  "if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Force; Write-Host 'Se borro el acceso directo anterior (Analistazzz).' };" ^
  "$lnk  = Join-Path $desk 'Control Strategy - GO.lnk';" ^
  "if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force };" ^
  "$sc   = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk);" ^
  "$sc.TargetPath       = $env:TARGET;" ^
  "$sc.WorkingDirectory = $env:DASH_DIR;" ^
  "$sc.Description      = 'Abrir Control Strategy - GO (Dashboard de Estrategia)';" ^
  "if ($env:ICON) { $sc.IconLocation = $env:ICON + ',0' };" ^
  "$sc.Save();" ^
  "Write-Host ('Acceso directo creado en: ' + $lnk)"

if errorlevel 1 goto :error

:: Refresca la cache de iconos del Explorador para que el icono nuevo se vea ya
ie4uinit.exe -show >nul 2>&1
ie4uinit.exe -ClearIconCache >nul 2>&1

echo.
echo Listo. Ya puedes abrir "Control Strategy - GO" desde el escritorio.
echo Si todavia ves el icono anterior, presiona F5 en el escritorio.
goto :fin

:error
echo.
echo ERROR: No se pudo crear el acceso directo.

:fin
echo.
pause
endlocal
