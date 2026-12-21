<#
retipificar_ivr.ps1 - Base HT (bd_historico) de Cartera_A - ANALISIS-022 - Equipo - 29-oct-2026
Reclasifica los eventos IVR ya cargados con la version vigente de las reglas (tipificacion v2).

Pasos (en este orden, ver 22vo_Pedido_Agente_Ejecutor_Tipificacion_v2.md):
  1. Respaldo de bd_historico (mysqldump) ANTES de todo. Este script no lo hace.
  2. & "<ruta>\base_ht\retipificar_ivr.ps1" -InstalarReglas
       instala sql\03_tipificacion_ivr_v2.sql (se puede repetir sin dano) y calcula la reclasificacion SIN escribir.
  3. & "<ruta>\base_ht\retipificar_ivr.ps1" -Aplicar -EsperadoCambios <N>
       N = "Filas a actualizar" del paso 2. Escribe en una sola transaccion; si algo no cuadra, deshace todo.
Sin -Aplicar no escribe nada en los eventos. Salida: salidas\retipificar_<fecha_hora>.json (solo conteos).
Codigo: 0 ok - 1 error.
#>
param(
    [switch]$InstalarReglas,
    [switch]$Aplicar,
    [int]$EsperadoCambios = -1
)
. (Join-Path $PSScriptRoot "comun.ps1")
$inicio = Get-Date
$envRuta = Join-Path $PSScriptRoot ".env"
New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot "salidas") | Out-Null
if (-not (Test-Path $envRuta)) { Write-Host "[ERROR] Falta $envRuta : la base HT no esta instalada"; exit 1 }
if ($Aplicar -and $EsperadoCambios -lt 0) { Write-Host "[ERROR] Con -Aplicar hay que indicar -EsperadoCambios (el numero del calculo previo)"; exit 1 }
if ($Aplicar -and $InstalarReglas) { Write-Host "[ERROR] Primero -InstalarReglas (calcula sin escribir) y despues, aparte, -Aplicar"; exit 1 }

if (-not (Abrir-Docker)) { Write-Host "[ERROR] Docker no esta corriendo y no se pudo abrir."; exit 1 }
Compose up -d mysql | Out-Null
if (-not (Esperar-MySql 4)) { Write-Host "[ERROR] La base no esta lista (docker logs $Contenedor)."; exit 1 }

if ($InstalarReglas) {
    $sql = Join-Path $PSScriptRoot "sql\03_tipificacion_ivr_v2.sql"
    if (-not (Test-Path $sql)) { Write-Host "[ERROR] Falta $sql"; exit 1 }
    Write-Host "Instalando las reglas IVR v2 (sql\03_tipificacion_ivr_v2.sql)..."
    if (-not (MySql-Archivo $sql)) { Write-Host "[ERROR] No se pudo aplicar 03_tipificacion_ivr_v2.sql"; exit 1 }
}

Write-Host "Preparando el cargador (version 1.1.0)..."
Compose --profile carga build cargador
if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] No se pudo construir la imagen del cargador."; exit 1 }

$argumentos = @("--profile", "carga", "run", "--rm", "cargador", "retipificar", "--canal", "IVR")
if ($Aplicar) { $argumentos += @("--aplicar", "--esperado-cambios", "$EsperadoCambios") }
Compose @argumentos
$codigo = $LASTEXITCODE
$ultimo = Get-ChildItem (Join-Path $PSScriptRoot "salidas") -Filter "retipificar_*.json" | Sort-Object LastWriteTime | Select-Object -Last 1
Write-Host ("Codigo {0} - {1} s - resumen: {2}" -f $codigo, [int]((Get-Date) - $inicio).TotalSeconds, $(if ($ultimo) { $ultimo.FullName } else { "(no se genero)" }))
exit $codigo
