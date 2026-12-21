<#
correr_modelo_cartera_a.ps1 · Modelo de recaudo de Cartera_A (cartera 57) · ANALISIS-010
Corre la imagen Docker del modelo para una noche. Si el código cambió, reconstruye la imagen antes de correr
(así nunca corre código viejo "en verde", el problema de cargador-cartera_b).

Uso (desde esta carpeta, en PowerShell):
  .\correr_modelo_cartera_a.ps1 -Modo prueba -Fuente csv      # en seco con los CSV de Agente_Ejecutor (sin base)
  .\correr_modelo_cartera_a.ps1 -Modo prueba                  # en seco contra bd_crm (solo lectura); no guarda grupos
  .\correr_modelo_cartera_a.ps1 -Modo oficial                 # corrida diaria (la que programa el Programador de tareas)
  .\correr_modelo_cartera_a.ps1 -Modo prueba -Corte 2026-10-20
  .\correr_modelo_cartera_a.ps1 -Modo prueba -Puntaje modelo  # con modelo\modelo_cartera_a.joblib (cuando Analista lo apruebe)
  .\correr_modelo_cartera_a.ps1 -Modo oficial -Turno tarde -EscribirObligacion   # 16:15: corte 16:00 y escribe P1–P4/Score en obligacion
  .\correr_modelo_cartera_a.ps1 -Modo prueba -Turno tarde                        # tarde en seco: solo archivos, no escribe
Códigos de salida: 0 ok · 1 error · 3 sin campaña vigente · 4 control falló (no se publica) · 5 sin conexión a la base ·
6 lista en archivos pero no se escribió en obligacion · 7 modelo no válido · 8 (v1.2.0) no se escribe: la campaña vigente no es la nueva del mes
Desde el 26-oct-2026: si la tarde oficial no escribe (cualquier código distinto de 0), avisa a Analista (aviso.ps1: Escritorio,
salidas\avisos.log y notificación de Windows).
Desde el 22-oct-2026: si Docker Desktop está cerrado, lo abre y espera hasta 3 minutos; y TODA salida, incluidos los
errores del arranque (Docker, .env, imagen), queda en salidas\historial_corridas.csv (estados ERROR_DOCKER, ERROR_ENV, ERROR_IMAGEN).
#>
param(
    [ValidateSet("prueba", "oficial")] [string]$Modo = "prueba",
    [ValidateSet("bd", "csv")] [string]$Fuente = "bd",
    [string]$Corte = "",
    [ValidateSet("simple", "modelo")] [string]$Puntaje = "simple",
    [switch]$Reconstruir,
    [switch]$EscribirMySQL,
    [ValidateSet("noche", "tarde")] [string]$Turno = "noche",
    [switch]$EscribirObligacion,
    [string]$Salidas = (Join-Path $PSScriptRoot "salidas"),
    [string]$EnvFile = (Join-Path $PSScriptRoot ".env"),
    [string]$DatosAgente_Ejecutor = (Join-Path (Split-Path $PSScriptRoot -Parent) "datos_Agente_Ejecutor")
)
$Imagen = "cartera_a-modelo:v1"
$inicio = Get-Date
$avisoPs1 = Join-Path $PSScriptRoot "aviso.ps1"
if (Test-Path $avisoPs1) { . $avisoPs1 }   # avisos a Analista (26-oct-2026); si falta, la corrida sigue igual

function Get-Huella {
    $archivos = @(Get-ChildItem (Join-Path $PSScriptRoot "cartera_a") -Filter *.py | Sort-Object Name)
    $archivos += @(Get-ChildItem (Join-Path $PSScriptRoot "pruebas") -Filter *.py | Sort-Object Name)
    $archivos += Get-Item (Join-Path $PSScriptRoot "requirements.txt")
    $archivos += Get-Item (Join-Path $PSScriptRoot "docker\Dockerfile")
    $partes = $archivos | ForEach-Object { "{0}:{1}" -f $_.Name, (Get-FileHash $_.FullName -Algorithm SHA256).Hash }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes(($partes -join "|"))
    $sha = [System.Security.Cryptography.SHA256]::Create().ComputeHash($bytes)
    return ([System.BitConverter]::ToString($sha) -replace "-", "").Substring(0, 16).ToLower()
}

# 0. Noche de la corrida y registro en el historial (se usa también en los errores del arranque)
if ($Turno -eq "tarde") {
    $noche = $(if ($Corte) { $Corte.Substring(0, 10) } else { (Get-Date).ToString("yyyy-MM-dd") }) + "_tarde"
} else {
    $noche = if ($Corte) { $Corte } elseif ((Get-Date).Hour -ge 20) { (Get-Date).ToString("yyyy-MM-dd") } else { (Get-Date).AddDays(-1).ToString("yyyy-MM-dd") }
}
$huella = Get-Huella
function Registrar([string]$estado, [int]$codigo) {
    New-Item -ItemType Directory -Force -Path $Salidas | Out-Null
    $historial = Join-Path $Salidas "historial_corridas.csv"
    if (-not (Test-Path $historial)) { "inicio,modo,fuente,noche,estado,codigo,segundos,imagen" | Out-File $historial -Encoding UTF8 }
    "{0},{1},{2},{3},{4},{5},{6},{7}" -f $inicio.ToString("yyyy-MM-dd HH:mm:ss"), $Modo, $Fuente, $noche, $estado, $codigo, `
        [int]((Get-Date) - $inicio).TotalSeconds, $huella | Out-File $historial -Append -Encoding UTF8
    # Aviso a Analista (26-oct-2026): la tarde oficial no reintenta y de ella salen las prioridades que usa Supervisor
    if ($Modo -eq "oficial" -and $Turno -eq "tarde" -and $codigo -ne 0 -and (Get-Command Avisar-Analista -ErrorAction SilentlyContinue)) {
        $motivo = switch ($codigo) {
            8 { "La campaña vigente no es la nueva del mes o hay más de una (regla del cambio de mes): no se escribió nada." }
            3 { "No hay campaña vigente de la cartera 57 en esa fecha: no se escribió nada." }
            default { "Estado $estado y código ${codigo}: no se escribieron las prioridades." }
        }
        Avisar-Analista ("Modelo Cartera_A: la tarde del " + ($noche -replace "_tarde$", "") + " no escribió") "$motivo En la base siguen las prioridades de la última corrida buena; decide si Supervisor las usa hoy."
    }
}

# 1. Docker disponible: si está cerrado, se abre Docker Desktop y se espera hasta 3 minutos
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    # 26-oct-2026: también la instalación por usuario (%LOCALAPPDATA%\Programs\DockerDesktop), que es la de la laptop de Analista
    $exe = @("$env:ProgramFiles\Docker\Docker\Docker Desktop.exe", "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe", "$env:LOCALAPPDATA\Docker\Docker Desktop.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($exe) {
        Write-Host "Docker no está corriendo: abriendo Docker Desktop y esperando hasta 3 minutos..."
        Start-Process -FilePath $exe | Out-Null
        $limite = (Get-Date).AddMinutes(3)
        do { Start-Sleep -Seconds 10; docker info *> $null } while ($LASTEXITCODE -ne 0 -and (Get-Date) -lt $limite)
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Docker no está corriendo y no se pudo iniciar en 3 minutos: abre Docker Desktop y vuelve a intentar."
        Registrar "ERROR_DOCKER" 1; exit 1
    }
    Write-Host "Docker listo."
}

# 2. La imagen debe corresponder al código; si no, se reconstruye
$etiqueta = docker image inspect $Imagen --format '{{ index .Config.Labels "org.empresa.codigo_sha" }}' 2>$null
$existe = ($LASTEXITCODE -eq 0)
if ($Reconstruir -or -not $existe -or ($etiqueta -ne $huella)) {
    Write-Host "Construyendo la imagen $Imagen (código $huella)..."
    docker build -f (Join-Path $PSScriptRoot "docker\Dockerfile") -t $Imagen --build-arg "CODIGO_SHA=$huella" $PSScriptRoot
    if ($LASTEXITCODE -ne 0) { Write-Host "[ERROR] Falló la construcción de la imagen."; Registrar "ERROR_IMAGEN" 1; exit 1 }
}

# 3. Corrida
New-Item -ItemType Directory -Force -Path $Salidas | Out-Null
$argumentos = @("run", "--rm", "-v", "${Salidas}:/salidas")
if ($Fuente -eq "bd") {
    if (-not (Test-Path $EnvFile)) { Write-Host "[ERROR] Falta $EnvFile : copia .env.ejemplo como .env y completa el usuario de solo lectura."; Registrar "ERROR_ENV" 1; exit 1 }
    $argumentos += @("--env-file", $EnvFile)
} else {
    $argumentos += @("-v", "${DatosAgente_Ejecutor}:/datos_Agente_Ejecutor:ro")
}
# La carpeta modelo se monta siempre que haya un modelo: con -Puntaje simple queda «en sombra» (solo da la probabilidad)
if (Test-Path (Join-Path $PSScriptRoot "modelo\modelo_cartera_a.joblib")) { $argumentos += @("-v", "$(Join-Path $PSScriptRoot 'modelo'):/modelo:ro") }
$argumentos += @($Imagen, "--modo", $Modo, "--fuente", $Fuente, "--puntaje", $Puntaje, "--turno", $Turno)
if ($Corte) { $argumentos += @("--corte", $Corte) }
if ($EscribirMySQL) { $argumentos += @("--escribir-mysql") }   # apagado salvo autorización de Analista (ver LEEME)
if ($EscribirObligacion) { $argumentos += @("--escribir-obligacion") }   # ANALISIS-012: P1–P4 y Score en obligacion (cartera 57)
& docker @argumentos
$codigo = $LASTEXITCODE

# 4. Resultado y registro de la corrida
$ruta = Join-Path $Salidas "$Modo\$noche\result.json"
$estado = "SIN_RESULTADO"
if (Test-Path $ruta) {
    $r = Get-Content $ruta -Raw -Encoding UTF8 | ConvertFrom-Json
    $estado = $r.estado
    Write-Host ("Estado: {0} · campaña {1} · prioridades {2}" -f $r.estado, $r.campana, ($r.prioridades | ConvertTo-Json -Compress))
    foreach ($e in $r.errores) { Write-Host "[ERROR] $e" }
    foreach ($a in $r.alertas) { Write-Host "[ALERTA] $a" }
}
Registrar $estado $codigo
exit $codigo
