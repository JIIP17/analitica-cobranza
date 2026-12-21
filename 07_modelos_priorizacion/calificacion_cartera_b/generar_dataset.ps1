# Ir a la carpeta base
Set-Location "D:\Workspace\02_Technology\scripts-python"

# Activar entorno virtual
& ".\scripts-python\Scripts\Activate.ps1"

# Ir a la carpeta del proyecto
Set-Location ".\cartera_b-ia"

Write-Host "Ejecutando consolidar_datos.py..."
py .\consolidar_datos.py
if ($LASTEXITCODE -ne 0) { Write-Host "Error en consolidar_datos.py"; exit $LASTEXITCODE }

Write-Host "Ejecutando generar_episodios.py..."
py .\generar_episodios.py
if ($LASTEXITCODE -ne 0) { Write-Host "Error en generar_episodios.py"; exit $LASTEXITCODE }

Write-Host "Ejecutando enriquecer_episodios.py..."
py .\enriquecer_episodios.py
if ($LASTEXITCODE -ne 0) { Write-Host "Error en enriquecer_episodios.py"; exit $LASTEXITCODE }

Write-Host "Ejecutando predecir.py..."
py .\predecir.py
if ($LASTEXITCODE -ne 0) { Write-Host "Error en predecir.py"; exit $LASTEXITCODE }

Write-Host "Proceso completado correctamente."