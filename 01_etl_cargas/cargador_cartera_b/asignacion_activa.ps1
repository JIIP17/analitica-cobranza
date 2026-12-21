<#
================================================================================
  asignacion_activa.ps1  -  Carga de ASIGNACION (tramo ACTIVA, banco CARTERA_B)
================================================================================

  QUE HACE
    Lee el Excel de asignacion que manda CARTERA_B, lo carga a la base de datos
    (Deudor / Obligacion / telefono / correo) y, al terminar, genera
    automaticamente el entregable IVR para el marcador.

  COMO SE USA  -  cualquiera de las tres da lo mismo:

    a) Ctrl+Shift+B                        (lo mas rapido)
    b) El boton Run / F5 de la extension de PowerShell
    c) Desde la terminal:
         .\asignacion_activa.ps1 Activa_20260806.xlsx
         .\asignacion_activa.ps1                       <- asume el de hoy
         .\asignacion_activa.ps1 Activa_20260806.xlsx -CampanaId 800   <- rara vez hace falta
         .\asignacion_activa.ps1 "D:\otra\ruta\Activa.xlsx" 

  DONDE SALEN LOS ARCHIVOS
    C:\Users\usuario\Downloads\out
      ivr_proveedor_ivr1_<campana>.csv   <- EL ENTREGABLE, lo que se sube al marcador
                                     Numero, Codigo, Cliente, Campo1
      asignacion_upsert.xlsx      <- auditoria: Excel original + IDs de la BD
      telefonos_invalidos.xlsx    <- contactos descartados (revisar)
      correos_invalidos.xlsx      <- idem, si los hubo
      result.json / errors.csv    <- bitacora de la corrida

  OJO: los archivos de 'out' SE SOBRESCRIBEN en cada corrida.
       Si necesitas conservar los de ayer, copialos antes.

  REQUISITO: Docker Desktop tiene que estar abierto (check verde).

  NOTA TECNICA: este script no usa 'exit'. Reporta el resultado en
  $LASTEXITCODE. Es a proposito: el boton Run de la extension carga el script
  DENTRO de tu sesion (dot-sourcing), y ahi un 'exit' cerraria la terminal
  entera en vez de solo el script.
================================================================================
#>

[CmdletBinding()]
param(
    # Nombre del Excel (se busca en Downloads) o ruta completa.
    [Parameter(Position = 0)]
    [string]$Archivo,

    # ID de campana. 0 = AUTO (lo normal): el contenedor resuelve la campana activa de la
    # cartera en la BD y usa esa. Solo se pasa a mano para forzar una campana concreta, y
    # aun asi el contenedor ABORTA si la que pasas no es la activa.
    #
    # Antes esto estaba en duro (791) y a inicio de mes, cuando CARTERA_B abria campana nueva, la
    # carga entraba a la campana del mes anterior sin que nada lo notara. Como el upsert
    # retira lo que no viene en el archivo, eso puede desactivar obligaciones vivas.
    [int]$CampanaId = 0,

    # Clave del Excel. Por defecto se calcula: CARTERA_B + anio + mes.
    # Solo la pasas a mano si CARTERA_B cambia el patron.
    # (Se llama Clave y no Password para que PSScriptAnalyzer no exija
    #  SecureString: aqui no aportaria nada, el valor va a Docker en claro.)
    [string]$Clave,

    # Carpeta de salida.
    [string]$OutDir = "$env:USERPROFILE\Downloads\out",

    # Poner -SinIvr si solo quieres cargar la BD sin generar el IVR.
    [switch]$SinIvr
)

$ErrorActionPreference = 'Stop'

$IMAGEN    = 'cargador-cartera_b:dev'
$ENV_FILE  = Join-Path $PSScriptRoot '.env.local'
$CarpetaOriginal = (Get-Location).Path
$Codigo    = 0

# Ejecuta un comando externo en silencio y devuelve SOLO su codigo de salida.
# Necesario porque con $ErrorActionPreference='Stop', cualquier cosa que docker
# escriba en stderr revienta el script antes de que podamos leer el codigo.
# Aqui bajamos la preferencia solo durante la llamada y la restauramos.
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

# Busca la asignacion del dia aceptando los dos nombres con los que puede llegar:
#   Activa_20260916.xlsx                                 <- el nombre corto de siempre
#   Asignacion Banca Personas Activa 20260916_EMPRESA.xlsx   <- como lo manda CARTERA_B
#
# OJO 1: el nombre real del banco lleva TILDE en la primera palabra. Este .ps1 es ASCII
# puro y no tiene BOM: si se escribe esa tilde aqui, Windows PowerShell 5.1 lee el archivo
# como ANSI, el patron deja de coincidir y falla en silencio. Por eso el comodin ancla en
# "Banca Personas Activa", que no lleva tilde, y nunca toca ese caracter.
#
# OJO 2: el patron NO puede ser un simple "*Activa*<fecha>*". En Downloads conviven los
# "Reporte de Pagos ACTIVA EMPRESA <fecha>_.xlsx", que calzarian con ese comodin y se cargarian
# como si fueran la asignacion. Verificado el 2026-09-16: con el patron suelto, el 20260811
# devolvia 2 archivos y uno era el reporte de pagos.
function Find-ArchivoAsignacion {
    param([Parameter(Mandatory)][string]$Carpeta,
          [Parameter(Mandatory)][string]$Fecha)      # yyyyMMdd

    $exacto = Join-Path $Carpeta ("Activa_{0}.xlsx" -f $Fecha)
    if (Test-Path -LiteralPath $exacto) { return $exacto }

    $hit = Get-ChildItem -LiteralPath $Carpeta -Filter '*.xlsx' -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notlike '~$*' -and $_.Name -like "*Banca Personas Activa*$Fecha*" } |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if ($hit) { return $hit.FullName }
    return $null
}

# Docker recibe SIEMPRE un nombre ASCII y sin espacios. Si el archivo llego con el nombre
# largo del banco, se COPIA (no se renombra) a Activa_<fecha>.xlsx: asi se conserva el
# original para auditoria, que es justo lo que se perdia al renombrar a mano.
function ConvertTo-NombreCanonico {
    param([Parameter(Mandatory)][string]$Ruta)

    $carpeta = Split-Path -Parent $Ruta
    $nombre  = Split-Path -Leaf   $Ruta
    if ($nombre -match '^Activa_\d{8}\.xlsx$') { return $Ruta }

    if ($nombre -match '(20\d{6})') { $fecha = $Matches[1] }
    else                             { $fecha = Get-Date -Format 'yyyyMMdd' }

    $destino = Join-Path $carpeta ("Activa_{0}.xlsx" -f $fecha)
    Copy-Item -LiteralPath $Ruta -Destination $destino -Force
    Write-Host "  (copiado a $(Split-Path -Leaf $destino) para la carga; el original se conserva)" -ForegroundColor DarkGray
    return $destino
}

try {
    # El script se ancla a su propia carpeta, asi funciona lo llames desde
    # donde lo llames. Al final la restauramos (ver el 'finally').
    Set-Location -LiteralPath $PSScriptRoot

    # ------------------------------------------------------------ validaciones

    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'No encuentro el comando docker. Instala Docker Desktop.'
    }

    if ((Invoke-Silencioso @('docker', 'info')) -ne 0) {
        throw @'
Docker Desktop no esta corriendo.

  Abrelo desde el menu inicio y espera el check verde (1-2 min).
  Para que arranque solo: Docker Desktop -> engranaje -> General ->
  "Start Docker Desktop when you sign in to your computer".
'@
    }

    if ((Invoke-Silencioso @('docker', 'image', 'inspect', $IMAGEN)) -ne 0) {
        throw "No existe la imagen '$IMAGEN'. Construyela con:  docker build -f docker/Dockerfile -t $IMAGEN ."
    }

    if (-not (Test-Path -LiteralPath $ENV_FILE)) {
        throw "No encuentro .env.local en $PSScriptRoot (ahi van las credenciales de la BD)."
    }

    # ----------------------------------------------------------- archivo Excel

    $CarpetaBusqueda = "$env:USERPROFILE\Downloads"

    if (-not $Archivo) {
        # Sin argumento: busco la asignacion de hoy con cualquiera de sus dos nombres.
        $hoy = Get-Date -Format 'yyyyMMdd'
        $encontrado = Find-ArchivoAsignacion -Carpeta $CarpetaBusqueda -Fecha $hoy
        if ($encontrado) {
            $Archivo = $encontrado
            Write-Host "  (sin argumento: encontre $(Split-Path -Leaf $encontrado))" -ForegroundColor DarkGray
        } else {
            # No esta: dejo el nombre canonico para que el mensaje de error sea claro.
            $Archivo = Join-Path $CarpetaBusqueda ("Activa_{0}.xlsx" -f $hoy)
        }
    }

    # Si te dieron solo el nombre, lo busco en Downloads.
    if ($Archivo -notmatch '[\\/]') {
        $Archivo = Join-Path $CarpetaBusqueda $Archivo
    }
    $Archivo = [System.IO.Path]::GetFullPath($Archivo)

    if (-not (Test-Path -LiteralPath $Archivo)) {
        # Si no esta, listo solo las asignaciones (Activa_*.xlsx) de esa carpeta.
        # A proposito NO listo todos los .xlsx: en Downloads hay decenas de
        # archivos sin relacion y sugerir uno cualquiera induce al error.
        $carpetaBusqueda = Split-Path -Parent $Archivo
        $candidatos = @(
            Get-ChildItem -LiteralPath $carpetaBusqueda -Filter '*.xlsx' -File -ErrorAction SilentlyContinue |
                Where-Object {
                    $_.Name -notlike '~$*' -and
                    ($_.Name -like 'Activa_*.xlsx' -or $_.Name -like '*Banca Personas Activa*')
                } |
                Sort-Object LastWriteTime -Descending |
                Select-Object -First 5
        )

        $mensaje = "No existe el archivo:`n  $Archivo"
        if ($candidatos.Count -gt 0) {
            $mensaje += "`n`n  Asignaciones en $($carpetaBusqueda):`n"
            foreach ($c in $candidatos) {
                $mensaje += "`n    {0,-26} {1}  {2,6:N0} KB" -f $c.Name, $c.LastWriteTime.ToString('dd/MM HH:mm'), ($c.Length / 1KB)
            }
            $mensaje += "`n`n  La mas reciente:`n    .\asignacion_activa.ps1 $($candidatos[0].Name)"
        } else {
            $mensaje += "`n`n  Tampoco hay ninguna asignacion en esa carpeta (ni Activa_*.xlsx ni el nombre largo del banco)."
            $mensaje += "`n  Si el archivo tiene otro nombre, pasaselo:"
            $mensaje += "`n    .\asignacion_activa.ps1 ""nombre del archivo.xlsx"""
        }
        throw $mensaje
    }

    # El archivo puede haber llegado con el nombre largo del banco: lo dejamos con el
    # nombre canonico antes de pasarselo a Docker.
    $Archivo = ConvertTo-NombreCanonico -Ruta $Archivo

    # Docker monta CARPETAS, no archivos sueltos: monto la carpeta que lo
    # contiene y adentro del contenedor el Excel se llama /data/<nombre>.
    $DataDir  = Split-Path -Parent $Archivo
    $NombreEx = Split-Path -Leaf   $Archivo

    if (-not $Clave) { $Clave = '<OCULTO>' + (Get-Date -Format 'yyyyMM') }

    if (-not (Test-Path -LiteralPath $OutDir)) {
        New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
    }

    $bloqueados = @(Get-ArchivosBloqueados -Carpeta $OutDir -Nombres @(
        "ivr_proveedor_ivr1_$CampanaId.csv",
        'asignacion_upsert.xlsx',
        'telefonos_invalidos.xlsx',
        'correos_invalidos.xlsx',
        'result.json',
        'errors.csv'
    ))
    if ($bloqueados.Count -gt 0) {
        throw @"
Tienes abiertos estos archivos de salida y Windows no deja sobrescribirlos:

  $($bloqueados -join "`n  ")

  Cierralos en Excel y vuelve a correr.
"@
    }

    # ----------------------------------------------------------------- resumen

    Write-Host ''
    Write-Host '  ASIGNACION ACTIVA - CARTERA_B' -ForegroundColor Cyan
    Write-Host '  ------------------------------------------------------------'
    Write-Host "  Archivo   : $NombreEx"
    Write-Host "  Carpeta   : $DataDir"
    Write-Host "  Campana   : $(if ($CampanaId -gt 0) { $CampanaId } else { 'auto (la activa de la cartera en BD)' })"
    Write-Host "  Clave     : $Clave"
    Write-Host "  Salida    : $OutDir"
    Write-Host "  IVR auto  : $(if ($SinIvr) { 'no' } else { 'si' })"
    Write-Host '  ------------------------------------------------------------'
    Write-Host ''

    # ------------------------------------------------------------------ correr
    # Todo lo que va ANTES de la imagen es config de Docker -> rutas Windows.
    # Todo lo que va DESPUES corre dentro del contenedor -> /data y /out.

    # CAMPANA_ID solo viaja si se pidio a mano; si no, el contenedor la resuelve contra la BD.
    $envCampana = @()
    if ($CampanaId -gt 0) { $envCampana = @('-e', "CAMPANA_ID=$CampanaId") }

    $argumentos = @(
        'run', '--rm',
        '-v', "${DataDir}:/data",
        '-v', "${OutDir}:/out",
        '--env-file', $ENV_FILE,
        '-e', "EXCEL_PASSWORD=$Clave"
    ) + $envCampana + @(
        '-e', "IVR_PROVEEDOR_IVR1_AUTO=$(if ($SinIvr) { '0' } else { '1' })",
        $IMAGEN,
        'python', '-m', 'app.tools.run_local',
        '--type', 'Asignacion',
        '--file', "/data/$NombreEx",
        '--out-dir', '/out'
    )

    $anterior = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try   { & docker @argumentos; $Codigo = $LASTEXITCODE }
    finally { $ErrorActionPreference = $anterior }

    # ---------------------------------------------------------------- cierre

    Write-Host ''
    if ($Codigo -eq 0) {
        Write-Host '  Corrio bien.' -ForegroundColor Green
        Write-Host ''
        Write-Host '  QUE REVISAR EN EL JSON DE ARRIBA:' -ForegroundColor Yellow
        Write-Host '    oblig_retired  -> obligaciones que NO vinieron hoy y se desactivaron.'
        Write-Host '                      Si sale un numero alto respecto al total, confirma'
        Write-Host '                      con CARTERA_B antes de darlo por bueno: puede ser cartera'
        Write-Host '                      retirada, o un archivo que llego incompleto.'
        Write-Host '    row_errors     -> deberia ser 0.'
        Write-Host '    deudor_upserted vs deudor_transform -> si difieren, son personas con'
        Write-Host '                      mas de un credito. Normal.'
        Write-Host ''
        Write-Host "  Archivos en: $OutDir" -ForegroundColor Green
    } else {
        Write-Host "  Fallo con codigo $Codigo" -ForegroundColor Red
        switch ($Codigo) {
            3 { Write-Host '    -> Faltan hojas o no cuadran los encabezados (ASIGNACION / TELEFONO / CORREO).' }
            4 { Write-Host '    -> No encontro el archivo dentro del contenedor. Revisa el nombre.' }
            5 { Write-Host '    -> No pudo abrir el Excel: password incorrecta.' }
            6 { Write-Host '    -> Campana: la que pasaste no es la activa de la cartera, o no se pudo'
                Write-Host '       resolver contra la BD. NO se cargo nada. Lee el mensaje de arriba:'
                Write-Host '       a inicio de mes suele ser que CARTERA_B abrio campana nueva.' }
            default { Write-Host '    -> Revisa el mensaje de arriba.' }
        }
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
