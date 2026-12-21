<#
instalar_base_ht.ps1 · Base HT (bd_historico) de Cartera_A · ANALISIS-015 · Equipo · 26-oct-2026
Crea o actualiza la base HT en un MySQL en Docker en esta laptop (J1, Analista 20-oct-2026). Se puede volver a correr sin daño.

Uso (PowerShell, desde cualquier carpeta):
  & "<ruta>\base_ht\instalar_base_ht.ps1"            # instala o actualiza
  & "<ruta>\base_ht\instalar_base_ht.ps1" -Revisar   # solo muestra cómo está; no cambia nada

Qué hace:
  1. Si no existe .env, lo crea con claves nuevas (aleatorias; no se muestran ni se guardan en otro lado).
  2. Levanta el contenedor bd_historico-mysql (MySQL 8.0, solo en 127.0.0.1, puerto 3307; datos en el volumen bd_historico_datos,
     que no se borra al apagar la laptop ni al reiniciar Docker).
  3. Si la base está vacía, crea el esquema bd_historico (44 tablas, 5 vistas y semillas: diseño ANALISIS-008 v0.8) y aplica los
     ajustes de la fase 1 (sql\02_ajustes_fase1.sql). Si ya tiene las 44 tablas, solo vuelve a aplicar los ajustes.
  4. Crea o actualiza los usuarios ht_carga (carga) y ht_lectura (consulta), solo sobre bd_historico.
  5. Deja salidas\instalacion_<fecha_hora>.json (sin claves).
Nunca toca bd_crm ni el RDS. No toca el Docker del modelo (cartera_a-modelo) ni sus tareas.
#>
param([switch]$Revisar)
. (Join-Path $PSScriptRoot "comun.ps1")
$inicio = Get-Date
$envRuta = Join-Path $PSScriptRoot ".env"
$salidas = Join-Path $PSScriptRoot "salidas"
New-Item -ItemType Directory -Force -Path $salidas | Out-Null

if (-not (Abrir-Docker)) { Write-Host "[ERROR] Docker no está corriendo y no se pudo abrir: abre Docker Desktop y vuelve a intentar."; exit 1 }

function Estado {
    $c = docker inspect -f "{{.State.Status}} / {{.State.Health.Status}}" $Contenedor 2>$null
    if (-not $c) { Write-Host "Contenedor $Contenedor : NO EXISTE"; return }
    Write-Host "Contenedor $Contenedor : $c"
    $r = MySql-Root "SELECT table_type, COUNT(*) FROM information_schema.tables WHERE table_schema = 'bd_historico' GROUP BY table_type;
SELECT CONCAT('archivos ', COUNT(*)) FROM bd_historico.ht_archivo; SELECT CONCAT('eventos IVR ', COUNT(*)) FROM bd_historico.ht_evento WHERE canal = 'IVR';"
    $r | ForEach-Object { Write-Host "  $_" }
}

if ($Revisar) { Estado; exit 0 }

# 1. Claves
if (-not (Test-Path $envRuta)) {
    $ejemplo = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot "plantilla_env.txt"))
    $txt = $ejemplo -replace '(?m)^HT_ROOT_PASSWORD=.*$', ("HT_ROOT_PASSWORD=" + (Clave-Nueva)) `
                    -replace '(?m)^HT_CARGA_PASSWORD=.*$', ("HT_CARGA_PASSWORD=" + (Clave-Nueva)) `
                    -replace '(?m)^HT_LECTURA_PASSWORD=.*$', ("HT_LECTURA_PASSWORD=" + (Clave-Nueva))
    $txt = $txt -replace '(?m)^# Base HT \(bd_historico\) · plantilla del \.env\..*$', ('# Base HT (bd_historico) · creado por instalar_base_ht.ps1 el ' + (Get-Date).ToString('yyyy-MM-dd HH:mm') + '.')
    Escribir-Utf8 $envRuta $txt
    Write-Host "[OK] .env creado con claves nuevas (no se muestran)."
}
$cfg = Leer-Env $envRuta
foreach ($k in @("HT_ROOT_PASSWORD", "HT_CARGA_PASSWORD", "HT_LECTURA_PASSWORD")) {
    if (-not $cfg[$k] -or $cfg[$k] -notmatch '^[A-Za-z0-9]{16,}$') { Write-Host "[ERROR] $k vacía o con caracteres no permitidos en .env"; exit 1 }
}

# 2. Contenedor
Compose up -d mysql
if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] No se pudo levantar el contenedor (revisa el mensaje de arriba)."; exit 1 }
Write-Host "Esperando a que MySQL esté listo (la primera vez tarda 1–2 minutos)..."
if (-not (Esperar-MySql 4)) { Write-Host "[ERROR] MySQL no quedó listo en 4 minutos: docker logs $Contenedor"; exit 1 }

# 3. Esquema
$n = [int]((MySql-Root "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'bd_historico' AND table_type = 'BASE TABLE';") | Select-Object -Last 1)
if ($n -eq 0) {
    Write-Host "Creando el esquema bd_historico (44 tablas, 5 vistas y semillas)..."
    if (-not (MySql-Archivo (Join-Path $PSScriptRoot "sql\01_bd_historico_v08.sql"))) { Write-Host "[ERROR] Falló 01_bd_historico_v08.sql (no se completó el esquema)"; exit 1 }
} elseif ($n -ne 44) {
    Write-Host "[ERROR] El esquema bd_historico tiene $n tablas (se esperaban 0 o 44). No se cambia nada: avisa a Equipo."; exit 1
} else {
    Write-Host "El esquema bd_historico ya existe (44 tablas)."
}
if (-not (MySql-Archivo (Join-Path $PSScriptRoot "sql\02_ajustes_fase1.sql"))) { Write-Host "[ERROR] Falló 02_ajustes_fase1.sql"; exit 1 }

# 4. Usuarios (las claves salen del .env y entran por la entrada estándar)
$uc = $cfg["HT_CARGA_USER"]; if (-not $uc) { $uc = "ht_carga" }
$ul = $cfg["HT_LECTURA_USER"]; if (-not $ul) { $ul = "ht_lectura" }
$sqlUsuarios = @"
CREATE USER IF NOT EXISTS '$uc'@'%' IDENTIFIED BY '$($cfg["HT_CARGA_PASSWORD"])';
ALTER USER '$uc'@'%' IDENTIFIED BY '$($cfg["HT_CARGA_PASSWORD"])';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE TEMPORARY TABLES ON bd_historico.* TO '$uc'@'%';
CREATE USER IF NOT EXISTS '$ul'@'%' IDENTIFIED BY '$($cfg["HT_LECTURA_PASSWORD"])';
ALTER USER '$ul'@'%' IDENTIFIED BY '$($cfg["HT_LECTURA_PASSWORD"])';
GRANT SELECT, SHOW VIEW ON bd_historico.* TO '$ul'@'%';
FLUSH PRIVILEGES;
"@
MySql-Root $sqlUsuarios | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] No se pudieron crear los usuarios"; exit 1 }

# 5. Comprobación y registro
$tablas = [int]((MySql-Root "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'bd_historico' AND table_type = 'BASE TABLE';") | Select-Object -Last 1)
$vistas = [int]((MySql-Root "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'bd_historico' AND table_type = 'VIEW';") | Select-Object -Last 1)
$reglas = [int]((MySql-Root "SELECT COUNT(*) FROM bd_historico.map_tipif_ht WHERE canal = 'IVR';") | Select-Object -Last 1)
$control = (MySql-Root "SELECT pct_control FROM bd_historico.cfg_cartera WHERE cartera_id = 57;") | Select-Object -Last 1
$usuarios = [int]((MySql-Root "SELECT COUNT(*) FROM mysql.user WHERE user IN ('$uc', '$ul');") | Select-Object -Last 1)
$version = (MySql-Root "SELECT VERSION();") | Select-Object -Last 1
$puerto = docker port $Contenedor 3306 2>$null
$ok = ($tablas -eq 44 -and $vistas -eq 5 -and $reglas -gt 0 -and $usuarios -eq 2)
$res = [ordered]@{ fecha = $inicio.ToString("yyyy-MM-dd HH:mm:ss"); ok = $ok; mysql = $version; puerto = ($puerto -join ", ");
                   tablas = $tablas; vistas = $vistas; reglas_ivr = $reglas; pct_control_57 = $control; usuarios = $usuarios;
                   segundos = [int]((Get-Date) - $inicio).TotalSeconds }
Escribir-Utf8 (Join-Path $salidas ("instalacion_" + $inicio.ToString("yyyyMMdd_HHmmss") + ".json")) ($res | ConvertTo-Json)
Write-Host ("{0} Base HT: MySQL {1} · {2} tablas · {3} vistas · {4} reglas IVR · control 57 = {5} · usuarios {6} · escucha en {7}" -f `
    $(if ($ok) { "[OK]" } else { "[ERROR]" }), $version, $tablas, $vistas, $reglas, $control, $usuarios, ($puerto -join ", "))
if (-not $ok) { exit 1 }
exit 0
