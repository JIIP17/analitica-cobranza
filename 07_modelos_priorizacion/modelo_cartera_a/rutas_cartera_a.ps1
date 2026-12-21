<#
rutas_cartera_a.ps1 · Modelo Cartera_A (cartera 57) · dónde se guarda cada cosa (TAREA-085, Analista 18-11-2026; ANALISIS-074 r2)
Lo usan correr_modelo_cartera_a.ps1, correr_nocturno.ps1, aviso.ps1 y volver_atras_085.ps1. No corre solo.
  · EMPRESA_DIR_CARTERA_A (variable de entorno o línea del .env de esta carpeta) = OneDrive\BD_HISTORICO_Cartera_A\ESTRATEGIA_DIARIA.
      oficial  → <EMPRESA_DIR_CARTERA_A>\AAAA-MM\Estrategia DD-MM (57-Cartera_A)\  (la tarde, en su subcarpeta tarde\)
      control  → <EMPRESA_DIR_CARTERA_A>\_control\  (historial_corridas.csv, avisos.log, estado\grupos_<campaña>.csv)
      prueba   → salidas\prueba\ de esta carpeta, como siempre (las pruebas no van a OneDrive)
  · Sin EMPRESA_DIR_CARTERA_A: todo como antes, en salidas\ de esta carpeta.
  · Si la carpeta EMPRESA_DIR_CARTERA_A no existe, NO se crea (Revision-074-01): la corrida se detiene y el fallo queda en
    salidas\historial_corridas.csv de esta carpeta (ERROR_RUTA).
  · La primera vez COPIA (no mueve) a _control la memoria del modelo de cada campaña, el historial y los avisos, y verifica
    cada copia. Si la memoria está vacía o hay dos versiones distintas sin una clara más nueva, se detiene (Revision-074-02).
#>
function Get-RutasCartera_A {
    $local = Join-Path $PSScriptRoot "salidas"
    $base = $env:EMPRESA_DIR_CARTERA_A
    if (-not $base) {
        $envFile = Join-Path $PSScriptRoot ".env"
        if (Test-Path -LiteralPath $envFile) {
            # Solo se lee esta línea; el resto del .env (claves) no se toca ni se muestra
            $linea = Get-Content -LiteralPath $envFile -Encoding UTF8 | Where-Object { $_ -match '^\s*EMPRESA_DIR_CARTERA_A\s*=' } | Select-Object -Last 1
            if ($linea) { $base = ($linea -replace '^\s*EMPRESA_DIR_CARTERA_A\s*=\s*', '').Trim().Trim('"').Trim("'") }
        }
    }
    if ($base) {
        return [pscustomobject]@{ Oficial = $base; Prueba = $local; Control = (Join-Path $base "_control"); Estructura = "mensual"; Local = $local
                                  Disponible = (Test-Path -LiteralPath $base -PathType Container) }
    }
    return [pscustomobject]@{ Oficial = $local; Prueba = $local; Control = $local; Estructura = "antigua"; Local = $local; Disponible = $true }
}

# Carpeta de una noche ("2026-11-20" o "2026-11-20_tarde") donde quedan result.json, listas y foto. No crea nada.
function Get-CarpetaNoche($Rutas, [string]$Modo, [string]$Noche) {
    if ($Modo -eq "oficial" -and $Rutas.Estructura -eq "mensual") {
        $dia = [datetime]::ParseExact($Noche.Substring(0, 10), "yyyy-MM-dd", $null)
        $d = Join-Path $Rutas.Oficial ("{0}\Estrategia {1} (57-Cartera_A)" -f $dia.ToString("yyyy-MM"), $dia.ToString("dd-MM"))
        if ($Noche.EndsWith("_tarde")) { $d = Join-Path $d "tarde" }
        return $d
    }
    $raiz = if ($Modo -eq "oficial") { $Rutas.Oficial } else { $Rutas.Prueba }
    return (Join-Path $raiz "$Modo\$Noche")
}

# Fallos que impiden usar OneDrive: van al historial de salidas\ de esta carpeta (siempre accesible)
function Add-FallaLocalCartera_A($Rutas, [string]$Modo, [string]$Fuente, [string]$Noche, [string]$Estado, [int]$Codigo, [datetime]$Inicio, [string]$Huella = "") {
    New-Item -ItemType Directory -Force -Path $Rutas.Local | Out-Null
    $h = Join-Path $Rutas.Local "historial_corridas.csv"
    if (-not (Test-Path -LiteralPath $h)) { "inicio,modo,fuente,noche,estado,codigo,segundos,imagen" | Out-File -LiteralPath $h -Encoding UTF8 }
    "{0},{1},{2},{3},{4},{5},{6},{7}" -f $Inicio.ToString("yyyy-MM-dd HH:mm:ss"), $Modo, $Fuente, $Noche, $Estado, $Codigo, `
        [int]((Get-Date) - $Inicio).TotalSeconds, $Huella | Out-File -LiteralPath $h -Append -Encoding UTF8
}

function Get-LineasCartera_A([string]$Ruta) { return [System.IO.File]::ReadAllLines($Ruta).Count }

# Intentos fallidos de una noche oficial (sin OK y sin código 5, ANALISIS-073), juntando el historial de _control y los fallos
# locales de ruta o memoria. Dentro de cada historial cuenta cada fila (dos intentos en el mismo segundo son dos, Revision-074 r3);
# entre los dos historiales, una fila igual (la copia inicial) cuenta una sola vez: por cada clave se toma el mayor de los dos.
function Get-FallasNocheCartera_A($Rutas, [string]$Noche) {
    $archivos = @()
    if ($Rutas.Disponible) { $archivos += (Join-Path $Rutas.Control "historial_corridas.csv") }
    if ($Rutas.Estructura -eq "mensual") { $archivos += (Join-Path $Rutas.Local "historial_corridas.csv") }
    $maximo = @{}
    foreach ($a in @($archivos | Select-Object -Unique)) {
        if (-not (Test-Path -LiteralPath $a)) { continue }
        $cuenta = @{}
        foreach ($f in @(Import-Csv -LiteralPath $a -Encoding UTF8)) {
            if ($f.modo -eq "oficial" -and $f.noche -eq $Noche -and $f.estado -notlike "OK*" -and $f.codigo -ne "5") {
                $k = "$($f.inicio)|$($f.estado)|$($f.codigo)"
                $cuenta[$k] = 1 + [int]$cuenta[$k]
            }
        }
        foreach ($k in $cuenta.Keys) { if ($cuenta[$k] -gt [int]$maximo[$k]) { $maximo[$k] = $cuenta[$k] } }
    }
    $total = 0
    foreach ($v in $maximo.Values) { $total += $v }
    return $total
}

# Prepara _control. Devuelve "" si todo está bien, o el motivo para detener la corrida.
function Initialize-ControlCartera_A($Rutas) {
    if ($Rutas.Estructura -ne "mensual") { return "" }
    if (-not $Rutas.Disponible) { return "No existe la carpeta de OneDrive de Cartera_A: $($Rutas.Oficial)" }
    try {
        $estado = Join-Path $Rutas.Control "estado"
        New-Item -ItemType Directory -Force -Path $estado | Out-Null   # dentro de una raíz que ya existe
        $previo = Join-Path $Rutas.Local "oficial\estado"
        if (Test-Path -LiteralPath $previo) {
            foreach ($o in @(Get-ChildItem -LiteralPath $previo -Filter "grupos_*.csv" -File)) {   # por campaña
                $d = Join-Path $estado $o.Name
                if (-not (Test-Path -LiteralPath $d)) {
                    Copy-Item -LiteralPath $o.FullName -Destination $d
                    if ((Get-FileHash -LiteralPath $d).Hash -ne (Get-FileHash -LiteralPath $o.FullName).Hash) {
                        return "La copia de $($o.Name) a $estado no coincide con el original"
                    }
                    Write-Host "Memoria del modelo copiada: $($o.Name) → $estado"
                    continue
                }
                if ((Get-FileHash -LiteralPath $d).Hash -eq (Get-FileHash -LiteralPath $o.FullName).Hash) { continue }
                # Distintas: vale la de OneDrive solo si es ESTRICTAMENTE más nueva y no tiene menos clientes (la memoria solo crece).
                # Misma fecha con contenido distinto = no se sabe cuál es la buena → se detiene (Revision-074 r2)
                $fd = Get-Item -LiteralPath $d
                if (-not ($fd.LastWriteTime -gt $o.LastWriteTime) -or (Get-LineasCartera_A $d) -lt (Get-LineasCartera_A $o.FullName)) {
                    return "Memoria ambigua para $($o.Name): la de salidas\ es más nueva o más grande que la de _control. Revisar a mano antes de correr."
                }
            }
        }
        foreach ($g in @(Get-ChildItem -LiteralPath $estado -Filter "grupos_*.csv" -File)) {
            if ($g.Length -eq 0 -or (Get-LineasCartera_A $g.FullName) -lt 2) { return "Memoria vacía: $($g.FullName)" }
        }
        foreach ($n in "historial_corridas.csv", "avisos.log") {
            $o = Join-Path $Rutas.Local $n; $d = Join-Path $Rutas.Control $n
            if ((Test-Path -LiteralPath $o) -and -not (Test-Path -LiteralPath $d)) {
                Copy-Item -LiteralPath $o -Destination $d
                if ((Get-FileHash -LiteralPath $d).Hash -ne (Get-FileHash -LiteralPath $o).Hash) { return "La copia de $n a _control no coincide" }
            }
        }
    } catch {
        return "No se pudo preparar _control en OneDrive: $($_.Exception.Message)"
    }
    return ""
}
