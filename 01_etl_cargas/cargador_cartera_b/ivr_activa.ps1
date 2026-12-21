<#
================================================================================
  ivr_activa.ps1  -  Genera el entregable IVR (tramo ACTIVA, banco CARTERA_B)
================================================================================

  QUE HACE
    Arma el archivo de marcacion IVR consultando la BASE DE DATOS.
    NO lee ningun Excel. Trabaja con lo que ya este cargado.

    Esto es util cuando:
      - no llego archivo de CARTERA_B pero igual necesitas marcar
      - quieres regenerar el IVR mas tarde en el dia (ya excluye a quien
        pago, fue gestionado hoy, o tiene pago por aplicar)

    Si acabas de correr asignacion_activa.ps1, el IVR YA SE GENERO solo.
    Este script es para las veces que lo necesitas aparte.

  COMO SE USA  -  cualquiera de las tres da lo mismo:

    a) Ctrl+Shift+P -> "run task" -> "CARTERA_B: Generar solo el IVR"
    b) El boton Run / F5 de la extension de PowerShell
    c) Desde la terminal:
         .\ivr_activa.ps1
         .\ivr_activa.ps1 -CampanaId 800

  SALIDA
    C:\Users\usuario\Downloads\out\ivr_proveedor_ivr1_<campana>.csv
    Columnas: Numero, Codigo, Cliente, Campo1  (formato de la plataforma IVR)
    (se sobrescribe en cada corrida)

  REQUISITO: Docker Desktop abierto.

  NOTA TECNICA: este script no usa 'exit'. Reporta el resultado en
  $LASTEXITCODE. Es a proposito: el boton Run de la extension carga el script
  DENTRO de tu sesion (dot-sourcing), y ahi un 'exit' cerraria la terminal
  entera en vez de solo el script.
================================================================================
#>

[CmdletBinding()]
param(
    [int]$CampanaId = 784,
    [string]$OutDir = "$env:USERPROFILE\Downloads\out"
)

$ErrorActionPreference = 'Stop'

$IMAGEN    = 'cargador-cartera_b:dev'
$ENV_FILE  = Join-Path $PSScriptRoot '.env.local'
$CarpetaOriginal = (Get-Location).Path
$Codigo    = 0

# Ejecuta un comando externo en silencio y devuelve SOLO su codigo de salida.
# Necesario porque con $ErrorActionPreference='Stop', cualquier cosa que docker
# escriba en stderr revienta el script antes de que podamos leer el codigo.
function Invoke-Silencioso {
    param([Parameter(Mandatory)][string[]]$Comando)
    $anterior = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Comando[0] @($Comando[1..($Comando.Count - 1)]) 2>&1 | Out-Null
        return $LASTEXITCODE
    } catch {
        return 1
    } finally {
        $ErrorActionPreference = $anterior
    }
}

# Devuelve los archivos de salida que estan abiertos por otro programa.
# Windows bloquea el archivo mientras Excel lo tiene abierto, y el contenedor
# no puede sobrescribirlo: revienta con un traceback de Python ilegible.
# Mejor detectarlo antes y avisar en cristiano.
function Get-ArchivosBloqueados {
    param([string]$Carpeta, [string[]]$Nombres)
    $bloqueados = @()
    foreach ($n in $Nombres) {
        $ruta = Join-Path $Carpeta $n
        if (-not (Test-Path -LiteralPath $ruta)) { continue }
        try {
            $fs = [System.IO.File]::Open($ruta, 'Open', 'ReadWrite', 'None')
            $fs.Close()
            $fs.Dispose()
        } catch {
            $bloqueados += $n
        }
    }
    return $bloqueados
}

try {
    # Anclado a su propia carpeta: funciona lo llames desde donde lo llames.
    Set-Location -LiteralPath $PSScriptRoot

    # ------------------------------------------------------------ validaciones

    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'No encuentro el comando docker. Instala Docker Desktop.'
    }

    if ((Invoke-Silencioso @('docker', 'info')) -ne 0) {
        throw 'Docker Desktop no esta corriendo. Abrelo y espera el check verde (1-2 min).'
    }

    if ((Invoke-Silencioso @('docker', 'image', 'inspect', $IMAGEN)) -ne 0) {
        throw "No existe la imagen '$IMAGEN'. Construyela con:  docker build -f docker/Dockerfile -t $IMAGEN ."
    }

    if (-not (Test-Path -LiteralPath $ENV_FILE)) {
        throw "No encuentro .env.local en $PSScriptRoot (ahi van las credenciales de la BD)."
    }

    if (-not (Test-Path -LiteralPath $OutDir)) {
        New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
    }

    $bloqueados = @(Get-ArchivosBloqueados -Carpeta $OutDir -Nombres @("ivr_proveedor_ivr1_$CampanaId.csv"))
    if ($bloqueados.Count -gt 0) {
        throw @"
Tienes abierto el archivo de salida, y Windows no deja sobrescribirlo:

  $($bloqueados -join "`n  ")

  Cierralo en Excel y vuelve a correr.
"@
    }

    # ----------------------------------------------------------------- resumen

    Write-Host ''
    Write-Host '  IVR PROVEEDOR_IVR1 - CARTERA_B ACTIVA' -ForegroundColor Cyan
    Write-Host '  ------------------------------------------------------------'
    Write-Host "  Campana : $CampanaId"
    Write-Host "  Salida  : $OutDir"
    Write-Host '  Fuente  : base de datos (no lee Excel)'
    Write-Host '  ------------------------------------------------------------'
    Write-Host ''

    # ------------------------------------------------------------------ correr

    $argumentos = @(
        'run', '--rm',
        '-v', "${OutDir}:/out",
        '--env-file', $ENV_FILE,
        $IMAGEN,
        'python', '-m', 'app.tools.run_local',
        '--type', 'IVR_PROVEEDOR_IVR1',
        '--campana-id', "$CampanaId",
        '--out-dir', '/out'
    )

    $anterior = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try   { & docker @argumentos; $Codigo = $LASTEXITCODE }
    finally { $ErrorActionPreference = $anterior }

    # ------------------------------------------------------------------ cierre

    Write-Host ''
    if ($Codigo -eq 0) {
        $csv = Join-Path $OutDir "ivr_proveedor_ivr1_$CampanaId.csv"
        if (Test-Path -LiteralPath $csv) {
            $filas = (Get-Content -LiteralPath $csv | Measure-Object -Line).Lines - 1
            Write-Host "  Listo -> $csv" -ForegroundColor Green
            Write-Host "  $filas filas. Confirma que tenga sentido para la cartera del dia."
        } else {
            # El contenedor no genero el CSV: casi seguro la imagen tiene el
            # codigo viejo (el que exportaba .xlsx). Hay que reconstruirla.
            Write-Host '  ATENCION: la corrida dijo OK pero no hay CSV.' -ForegroundColor Yellow
            Write-Host '  Tu imagen de Docker tiene el codigo viejo. Reconstruyela:'
            Write-Host '    docker build -f docker/Dockerfile -t cargador-cartera_b:dev .'
        }
    } else {
        Write-Host "  Fallo con codigo $Codigo. Revisa el mensaje de arriba." -ForegroundColor Red
        Write-Host '  Si dice que no hay registros, revisa que la campana sea la correcta'
        Write-Host '  y que la asignacion de hoy ya este cargada.'
    }
    Write-Host ''
}
catch {
    Write-Host ''
    Write-Host "  ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host ''
    $Codigo = 1
}
finally {
    Set-Location -LiteralPath $CarpetaOriginal
}

$global:LASTEXITCODE = $Codigo
