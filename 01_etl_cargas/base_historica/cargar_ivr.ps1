<#
cargar_ivr.ps1 · Base HT (bd_historico) de Cartera_A · ANALISIS-015 · Equipo · 26-oct-2026
Carga en la base los reportes de IVR de una carpeta (busca en subcarpetas; nunca en «Errores»).

Uso (PowerShell, desde cualquier carpeta):
  & "<ruta>\base_ht\cargar_ivr.ps1" -Carpeta "<carpeta con los reportes de IVR>"
  & "<ruta>\base_ht\cargar_ivr.ps1" -Carpeta "<carpeta>" -SinCopiaCrm     # sin volver a copiar la 57 desde Crm_Sistema

Qué hace:
  1. Copia de Crm_Sistema (solo SELECT, con el usuario de solo lectura del .env del modelo) las campañas de la 57, sus
     obligaciones, sus deudores (id y documento; sin nombres) y sus teléfonos. Sirve para atribuir cada llamada.
  2. Lee cada archivo .csv/.xlsx de la carpeta. Los que no son reportes de IVR se saltan. Un archivo ya cargado (mismo
     contenido) se omite: volver a correrlo no duplica nada.
  3. Guarda cada fila tal cual (raw_ivr) y su evento normalizado y tipificado (ht_evento); lo que no se puede leer queda
     en ht_archivo_rechazo con su motivo.
  4. Deja salidas\carga_ivr_<fecha_hora>.json y .csv con el resumen por archivo (sin DNI, nombres ni números).
Los archivos originales no se mueven, no se renombran y no se modifican (la carpeta se monta de solo lectura).
#>
param(
    [Parameter(Mandatory = $true)] [string]$Carpeta,
    [switch]$SinCopiaCrm,
    [string]$CargadoPor = "Analista"
)
. (Join-Path $PSScriptRoot "comun.ps1")
$inicio = Get-Date
$envRuta = Join-Path $PSScriptRoot ".env"
New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot "salidas") | Out-Null

if (-not (Test-Path $envRuta)) { Write-Host "[ERROR] Falta $envRuta : corre primero instalar_base_ht.ps1"; exit 1 }
if (-not (Test-Path $Carpeta -PathType Container)) { Write-Host "[ERROR] No existe la carpeta: $Carpeta"; exit 1 }
$cfg = Leer-Env $envRuta
$crm_sx = $cfg["CRM_SISTEMA_ENV_ARCHIVO"]; if (-not $crm_sx) { $crm_sx = "../app_modelo_cartera_a/.env" }
$crm_sxRuta = if ([System.IO.Path]::IsPathRooted($crm_sx)) { $crm_sx } else { Join-Path $PSScriptRoot $crm_sx }
if (-not (Test-Path $crm_sxRuta)) { Write-Host "[ERROR] No encuentro el .env del modelo ($crm_sxRuta): de ahí sale el usuario de solo lectura de Crm_Sistema"; exit 1 }

if (-not (Abrir-Docker)) { Write-Host "[ERROR] Docker no está corriendo y no se pudo abrir: abre Docker Desktop y vuelve a intentar."; exit 1 }
Compose up -d mysql | Out-Null
if (-not (Esperar-MySql 4)) { Write-Host "[ERROR] La base no está lista (docker logs $Contenedor)."; exit 1 }

$env:IVR_CARPETA = (Resolve-Path $Carpeta).Path
$env:HT_CARGADO_POR = $CargadoPor
Write-Host "Preparando el cargador (la primera vez tarda unos minutos)..."
Compose --profile carga build cargador
if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] No se pudo construir la imagen del cargador."; exit 1 }

$argumentos = @("--profile", "carga", "run", "--rm", "cargador", "ivr", "--carpeta", "/datos/ivr")
if ($SinCopiaCrm) { $argumentos += "--sin-copia-crm" }
Compose @argumentos
$codigo = $LASTEXITCODE
$ultimo = Get-ChildItem (Join-Path $PSScriptRoot "salidas") -Filter "carga_ivr_*.json" | Sort-Object LastWriteTime | Select-Object -Last 1
Write-Host ("Código {0} · {1} s · resumen: {2}" -f $codigo, [int]((Get-Date) - $inicio).TotalSeconds, $(if ($ultimo) { $ultimo.FullName } else { "(no se generó)" }))
exit $codigo
