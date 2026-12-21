<#
validar_carga.ps1 - Base HT (bd_historico) de Cartera_A - ANALISIS-016 - Equipo - 26-oct-2026 - v1.1.0
Validacion independiente de la carga del IVR.

No arranca ni cambia nada: no abre Docker Desktop, no levanta ni recrea el MySQL (no usa "docker compose up" ni
"compose run"), no construye imagenes y no toca la base, Crm_Sistema ni los archivos de los IVR.
  - Exige que Docker este corriendo, que el contenedor bd_historico-mysql este "running" y "healthy", y que existan la imagen
    bd_historico-cargador:v1 y la red bd_historico_default. Si algo falta, se detiene con un mensaje y no hace nada.
  - Corre el validador en un contenedor temporal (docker run --rm) con la imagen existente, en solo lectura:
    cuenta ht_lectura + sesion de solo lectura; ht_carga solo para ver sus propios permisos (SHOW GRANTS);
    Crm_Sistema solo SELECT y SHOW GRANTS; la carpeta de los IVR y el .env del modelo montados de solo lectura.
  - Las claves pasan del .env a variables de este proceso y de ahi al contenedor por nombre (no van en la linea de
    comandos ni se muestran) y se borran al terminar.
Lo unico que escribe: una carpeta nueva por corrida, datos_Agente_Ejecutor\analisis016\corrida_<fecha_hora>\ (CSV y JSON agregados).

Uso (PowerShell, desde cualquier carpeta):
  & "<ruta>\base_ht\validacion\validar_carga.ps1" -Carpeta "<carpeta con los IVR que se cargaron>"
Codigo: 0 OK - 2 REVISAR - 3 NO_COMPROBADO (alguna comprobacion no se pudo hacer) - 1 ERROR.
#>
param(
    [Parameter(Mandatory = $true)] [string]$Carpeta,
    [string]$Salida
)
$base = Split-Path $PSScriptRoot -Parent
. (Join-Path $base "comun.ps1")        # solo se usan Leer-Env y $Contenedor
$Imagen = "bd_historico-cargador:v1"
$Red = "bd_historico_default"
$inicio = Get-Date

# 0. Entradas
$envRuta = Join-Path $base ".env"
if (-not (Test-Path $envRuta)) { Write-Host "[ERROR] Falta $envRuta : la base HT no esta instalada"; exit 1 }
if (-not (Test-Path $Carpeta -PathType Container)) { Write-Host "[ERROR] No existe la carpeta: $Carpeta"; exit 1 }
$carpetaAbs = (Resolve-Path $Carpeta).Path
if (@($carpetaAbs -split '[\\/]' | Where-Object { $_ -ieq 'Errores' }).Count -gt 0) {
    Write-Host "[ERROR] La carpeta indicada es (o esta dentro de) una carpeta Errores: no se valida."; exit 1
}
$cfg = Leer-Env $envRuta
$crm_sx = $cfg["CRM_SISTEMA_ENV_ARCHIVO"]; if (-not $crm_sx) { $crm_sx = "../app_modelo_cartera_a/.env" }
$crm_sxRuta = if ([System.IO.Path]::IsPathRooted($crm_sx)) { $crm_sx } else { Join-Path $base $crm_sx }
if (-not (Test-Path $crm_sxRuta)) { Write-Host "[ERROR] No encuentro el .env del modelo ($crm_sxRuta)"; exit 1 }
$crm_sxRuta = (Resolve-Path $crm_sxRuta).Path

# 1. Precondiciones (solo se mira; no se arranca nada)
docker info *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] Docker no esta corriendo. Este script no lo abre: abre Docker Desktop y vuelve a correrlo."; exit 1 }
$estado = docker inspect -f "{{.State.Status}}|{{.State.Health.Status}}" $Contenedor 2>$null
if ($estado -ne "running|healthy") { Write-Host "[ERROR] La base HT no esta lista ($Contenedor : $estado). Este script no la arranca."; exit 1 }
docker image inspect $Imagen *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] No existe la imagen $Imagen (se crea con la carga de ANALISIS-015). Este script no la construye."; exit 1 }
docker network inspect $Red *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] No existe la red $Red. Este script no la crea."; exit 1 }

# 2. Carpeta de salida de esta corrida (nueva; no se reemplazan corridas anteriores)
if (-not $Salida) { $Salida = Join-Path (Split-Path $base -Parent) "datos_Agente_Ejecutor\analisis016" }
New-Item -ItemType Directory -Force -Path $Salida | Out-Null
$Salida = (Resolve-Path $Salida).Path
$corrida = $inicio.ToString("yyyy-MM-dd_HH-mm-ss")
if (Test-Path (Join-Path $Salida "corrida_$corrida")) { Write-Host "[ERROR] Ya existe corrida_$corrida : espera un segundo y vuelve a correrlo."; exit 1 }

# 3. Validador en un contenedor temporal, con las claves por nombre de variable
$env:HT_LECTURA_USER = $(if ($cfg["HT_LECTURA_USER"]) { $cfg["HT_LECTURA_USER"] } else { "ht_lectura" })
$env:HT_LECTURA_PASSWORD = $cfg["HT_LECTURA_PASSWORD"]
$env:HT_CARGA_USER = $(if ($cfg["HT_CARGA_USER"]) { $cfg["HT_CARGA_USER"] } else { "ht_carga" })
$env:HT_CARGA_PASSWORD = $cfg["HT_CARGA_PASSWORD"]
$argumentos = @("run", "--rm", "--network", $Red, "--entrypoint", "python",
                "-e", "HT_HOST=mysql", "-e", "HT_PORT=3306", "-e", "HT_DB=bd_historico", "-e", "TZ=America/Lima",
                "-e", "CRM_SISTEMA_ENV=/config/crm_sistema.env",
                "-e", "HT_LECTURA_USER", "-e", "HT_LECTURA_PASSWORD", "-e", "HT_CARGA_USER", "-e", "HT_CARGA_PASSWORD",
                "-v", "$($crm_sxRuta):/config/crm_sistema.env:ro",
                "-v", "$($carpetaAbs):/datos/ivr:ro",
                "-v", "$($PSScriptRoot):/validacion:ro",
                "-v", "$($Salida):/salida_val",
                $Imagen, "-B", "/validacion/validar_carga.py", "--salidas", "/salida_val", "--corrida", $corrida, "--carpeta", "/datos/ivr")
try {
    & docker @argumentos
    $codigo = $LASTEXITCODE
} finally {
    Remove-Item Env:HT_LECTURA_USER, Env:HT_LECTURA_PASSWORD, Env:HT_CARGA_USER, Env:HT_CARGA_PASSWORD -ErrorAction SilentlyContinue
}

# 4. Resumen de ESTA corrida
$resumen = Join-Path $Salida "corrida_$corrida\resumen_analisis016.json"
if (Test-Path $resumen) {
    $r = Get-Content $resumen -Raw -Encoding UTF8 | ConvertFrom-Json
    $puntos = @($r.para_revisar | Where-Object { $_ })
    Write-Host ("Estado {0} - codigo {1} - {2} s - corrida_{3}" -f $r.estado, $codigo, [int]((Get-Date) - $inicio).TotalSeconds, $corrida)
    foreach ($p in $puntos) { Write-Host "  - $p" }
    Write-Host "Resumen: $resumen"
} else {
    Write-Host "[ERROR] No se genero el resumen de corrida_$corrida (codigo $codigo)"
    if ($codigo -eq 0) { $codigo = 1 }
}
exit $codigo
