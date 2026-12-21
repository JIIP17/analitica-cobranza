<#
correr_nocturno.ps1 · Modelo Cartera_A (cartera 57) · corrida nocturna con ventana 20:00–06:00 + recuperación (24-oct-2026)
La tarea «Modelo Cartera_A diario» lo llama cada 30 min entre las 20:00 y las 06:00, al iniciar sesión y, si se perdió la
hora, apenas la laptop esté disponible. Corre cada noche UNA sola vez; si ya salió bien, no repite.
  · Noche que corresponde: de 20:00 a 23:59 → hoy; de 00:00 a 19:59 → ayer. Se pasa como -Corte (corte 23:59:59).
    Así, si la laptop estuvo apagada toda la noche, la noche de ayer se recupera apenas se prenda (aunque sea de día);
    el resultado usa solo datos hasta las 23:59:59 de esa noche. No se recuperan noches más antiguas (decisión Analista 24-oct:
    cada corrida es acumulada, la siguiente ya incluye lo anterior; fines de semana casi no hay datos nuevos).
  · Ya hecha = salidas\oficial\<noche>\result.json con estado OK u OK_CON_ALERTAS → sale sin hacer nada.
  · Si falla (sin VPN, Docker...), reintenta en la siguiente media hora; máximo 6 intentos fallidos por noche.
  · Domingo (Analista, 26-oct-2026: nadie gestiona): la noche del domingo no corre. Si la noche que toca es domingo, se mira
    el sábado: si el sábado ya corrió, no hace nada; si no, lo recupera.
  · Aviso a Analista (Analista, 26-oct-2026: «al segundo intento q avise, pero q reintente»): al 2.º fallo de la misma noche (sigue
    reintentando), al 6.º (ya no reintenta) y cuando una noche con avisos se recupera. Ver aviso.ps1.
Uso manual (opcional): & ".\correr_nocturno.ps1"
#>
$ahora = Get-Date
$h = $ahora.Hour
$fecha = if ($h -ge 20) { $ahora.Date } else { $ahora.Date.AddDays(-1) }
# Domingo no se gestiona (Analista, 26-oct-2026): en lugar de la noche del domingo se mira la del sábado
if ($fecha.DayOfWeek -eq [DayOfWeek]::Sunday) { $fecha = $fecha.AddDays(-1) }
$noche = $fecha.ToString("yyyy-MM-dd")
$Salidas = Join-Path $PSScriptRoot "salidas"
$avisoPs1 = Join-Path $PSScriptRoot "aviso.ps1"
if (Test-Path $avisoPs1) { . $avisoPs1 }
function Avisar([string]$t, [string]$x) { if (Get-Command Avisar-Analista -ErrorAction SilentlyContinue) { Avisar-Analista $t $x } }

$res = Join-Path $Salidas "oficial\$noche\result.json"
if (Test-Path $res) {
    try { $r = Get-Content $res -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $r = $null }
    if ($r -and ($r.estado -like "OK*")) { Write-Host "Noche $noche ya corrida ($($r.estado)). Nada que hacer."; exit 0 }
}

$hist = Join-Path $Salidas "historial_corridas.csv"
if (Test-Path $hist) {
    $fallas = @(Import-Csv $hist -Encoding UTF8 | Where-Object { $_.modo -eq "oficial" -and $_.noche -eq $noche -and $_.estado -notlike "OK*" }).Count
    if ($fallas -ge 6) { Write-Host "Noche ${noche}: ya hubo $fallas intentos fallidos; no se reintenta (revisar historial)."; exit 1 }
}

Write-Host "Corrida nocturna de la noche $noche (corte $noche 23:59:59)..."
function Filas-Noche { if (Test-Path $hist) { @(Import-Csv $hist -Encoding UTF8 | Where-Object { $_.modo -eq "oficial" -and $_.noche -eq $noche }).Count } else { 0 } }
$filasAntes = Filas-Noche
$inicioIntento = Get-Date
& (Join-Path $PSScriptRoot "correr_modelo_cartera_a.ps1") -Modo oficial -Puntaje modelo -Corte $noche
$codigo = $LASTEXITCODE
if ((Filas-Noche) -eq $filasAntes) {
    # correr_modelo_cartera_a.ps1 no dejó ninguna fila (por ejemplo, por un error de sintaxis): se anota aquí como falla,
    # para que cuente para los reintentos y los avisos
    if (-not $codigo) { $codigo = 1 }
    New-Item -ItemType Directory -Force -Path $Salidas | Out-Null
    if (-not (Test-Path $hist)) { "inicio,modo,fuente,noche,estado,codigo,segundos,imagen" | Out-File $hist -Encoding UTF8 }
    "{0},oficial,bd,{1},ERROR_SCRIPT,{2},{3}," -f $inicioIntento.ToString("yyyy-MM-dd HH:mm:ss"), $noche, $codigo, [int]((Get-Date) - $inicioIntento).TotalSeconds |
        Out-File $hist -Append -Encoding UTF8
}
# Aviso a Analista: al 2.º fallo de esta noche (sigue reintentando cada 30 min), al 6.º (ya no) y si se recupera después de avisar
$fallasAhora = 0
if (Test-Path $hist) {
    $fallasAhora = @(Import-Csv $hist -Encoding UTF8 | Where-Object { $_.modo -eq "oficial" -and $_.noche -eq $noche -and $_.estado -notlike "OK*" }).Count
}
if ($codigo -ne 0) {
    if ($fallasAhora -eq 2) {
        Avisar "Modelo Cartera_A: la noche $noche falló 2 veces" "Sigue reintentando cada 30 minutos (hasta 6 intentos). Revisa la VPN y Docker. Último código: $codigo."
    } elseif ($fallasAhora -ge 6) {
        Avisar "Modelo Cartera_A: la noche $noche falló 6 veces" ("Ya no se reintenta. Para correrla a mano: & `"" + (Join-Path $PSScriptRoot "correr_modelo_cartera_a.ps1") + "`" -Modo oficial -Puntaje modelo -Corte $noche")
    }
} elseif ($fallasAhora -ge 2) {
    Avisar "Modelo Cartera_A: la noche $noche se recuperó" "Salió bien después de $fallasAhora intentos fallidos."
}
exit $codigo
