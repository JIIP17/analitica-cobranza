<#
volver_atras_085.ps1 · Modelo Cartera_A (cartera 57) · vuelta atrás de la TAREA-085 / ANALISIS-074 (Revision-074-03)
Devuelve Cartera_A a guardar en salidas\ de esta carpeta SIN repetir ninguna noche ya hecha en OneDrive.
Sin -Aplicar solo muestra lo que haría (no cambia nada). Con -Aplicar:
  0. Si en salidas\ hay un intento SIN OK de una noche que en OneDrive terminó OK (o una foto distinta), o la memoria de
     salidas\ es más nueva, se detiene ANTES de quitar la línea del .env y de restaurar el código (exit 2), para que el
     nocturno anterior no repita esa noche. Al final verifica que cada noche OK de OneDrive tenga un OK legible en salidas\.
  1. Por cada noche OK de OneDrive con result.json que falte en salidas\oficial\<noche>\: copia sus archivos (la foto a
     salidas\oficial\fotos\) y verifica cada copia con SHA-256. Nunca pisa una noche que ya esté en salidas\.
  2. Memoria del modelo (_control\estado\grupos_*.csv) → salidas\oficial\estado\, si la de OneDrive es más nueva;
     la de salidas\ se guarda antes como .antes_volver_085.
  3. historial_corridas.csv y avisos.log de _control → salidas\ (los de salidas\ se guardan antes como .antes_volver_085).
  4. Quita la línea EMPRESA_DIR_CARTERA_A del .env (copia previa .env.antes_volver_085).
  5. Con -SufijoBak (p. ej. ".bak_20261121_tarea085"): copia los .bak encima de los archivos del código (7 archivos,
     incluido Evolucion_Cuadrantes\evolucion_datos.py). rutas_cartera_a.ps1 y este script quedan (no estorban).
Al final comprueba que la variable EMPRESA_DIR_CARTERA_A no esté definida para el usuario ni para la máquina (si lo está, avisa:
hay que quitarla a mano). Uso: .\volver_atras_085.ps1  ·  .\volver_atras_085.ps1 -Aplicar -SufijoBak .bak_20261121_tarea085
#>
param([switch]$Aplicar, [string]$SufijoBak = "", [string]$Evolucion = "C:\Users\usuario\Desktop\Evolucion_Cuadrantes")
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "rutas_cartera_a.ps1")
$r = Get-RutasCartera_A
$hacer = if ($Aplicar) { "HECHO" } else { "haría" }
$problemas = @()
function Copiar-Verificado([string]$o, [string]$d) {
    if ($Aplicar) {
        New-Item -ItemType Directory -Force -Path (Split-Path $d) | Out-Null
        Copy-Item -LiteralPath $o -Destination $d
        if ((Get-FileHash -LiteralPath $d).Hash -ne (Get-FileHash -LiteralPath $o).Hash) { throw "Copia no verificada: $d" }
    }
    Write-Host "  [$hacer] $o → $d"
}

if ($r.Estructura -ne "mensual") {
    Write-Host "No hay EMPRESA_DIR_CARTERA_A configurado: Cartera_A ya guarda en salidas\. Solo se revisan los pasos 5 y la variable."
} elseif (-not $r.Disponible) {
    throw "No existe la carpeta de OneDrive $($r.Oficial): no se puede recuperar lo que hay ahí. Revisar OneDrive antes de volver atrás."
} else {
    $oficial = Join-Path $r.Local "oficial"
    function Get-EstadoMarcador([string]$ruta) {
        if (-not (Test-Path -LiteralPath $ruta)) { return "" }
        try { return [string](Get-Content -LiteralPath $ruta -Raw -Encoding UTF8 | ConvertFrom-Json).estado } catch { return "ILEGIBLE" }
    }
    # 1. Noches hechas en OneDrive (marcador result.json con OK). Revision-074 r2: si en salidas\ hay un marcador SIN OK de esa
    #    misma noche, es un conflicto: no se pisa y no se desactiva la ruta (el nocturno anterior repetiría la escritura)
    Write-Host "1. Noches de OneDrive que faltan en salidas\:"
    $nochesOK = @()
    foreach ($res in @(Get-ChildItem -LiteralPath $r.Oficial -Recurse -Filter "result.json" -File | Where-Object { $_.FullName -notlike "*\_control\*" })) {
        $dir = $res.Directory
        $esTarde = ($dir.Name -eq "tarde")
        $dn = if ($esTarde) { $dir.Parent } else { $dir }
        if ($dn.Name -notmatch '^Estrategia (\d{2})-(\d{2}) \(57-Cartera_A\)$') { continue }
        $anio = $dn.Parent.Name.Substring(0, 4)
        $noche = "{0}-{1}-{2}" -f $anio, $Matches[2], $Matches[1]
        if ($esTarde) { $noche += "_tarde" }
        if ((Get-EstadoMarcador $res.FullName) -notlike "OK*") { Write-Host "  $noche en OneDrive no terminó OK (no es una noche hecha; no se copia)"; continue }
        $nochesOK += $noche
        $destino = Join-Path $oficial $noche
        $local = Get-EstadoMarcador (Join-Path $destino "result.json")
        if ($local -like "OK*") { Write-Host "  $noche ya está OK en salidas\ (no se pisa)"; continue }
        if ($local) { $problemas += "Noche ${noche}: en salidas\ hay un intento '$local' y en OneDrive un OK. Resolver a mano (no se pisa)."; continue }
        foreach ($f in @(Get-ChildItem -LiteralPath $dir.FullName -File)) {
            if ($f.Name -like "foto_*.csv") {
                $df = Join-Path $oficial "fotos\$($f.Name)"
                if (Test-Path -LiteralPath $df) {
                    if ((Get-FileHash -LiteralPath $df).Hash -ne (Get-FileHash -LiteralPath $f.FullName).Hash) { $problemas += "Foto $($f.Name) distinta en salidas\ y en OneDrive: resolver a mano" }
                    else { Write-Host "  foto $($f.Name) ya está en fotos\" }
                    continue
                }
                Copiar-Verificado $f.FullName $df
            } else {
                Copiar-Verificado $f.FullName (Join-Path $destino $f.Name)
            }
        }
    }
    # 2. Memoria del modelo
    Write-Host "2. Memoria del modelo:"
    $est = Join-Path $r.Control "estado"
    if (Test-Path -LiteralPath $est) {
        foreach ($g in @(Get-ChildItem -LiteralPath $est -Filter "grupos_*.csv" -File)) {
            $d = Join-Path $oficial "estado\$($g.Name)"
            if (Test-Path -LiteralPath $d) {
                if ((Get-FileHash -LiteralPath $d).Hash -eq (Get-FileHash -LiteralPath $g.FullName).Hash) { Write-Host "  $($g.Name) igual en los dos"; continue }
                # Misma regla que al instalar (Revision-074 r3): la de OneDrive reemplaza a la de salidas\ solo si es ESTRICTAMENTE más
                # nueva y no tiene menos clientes; si no, se detiene antes de tocar la memoria activa
                if (-not ($g.LastWriteTime -gt (Get-Item -LiteralPath $d).LastWriteTime) -or (Get-LineasCartera_A $g.FullName) -lt (Get-LineasCartera_A $d)) {
                    $problemas += "Memoria $($g.Name) ambigua (la de OneDrive no es estrictamente más nueva o tiene menos clientes): revisar a mano"; continue
                }
                if ($Aplicar) { Copy-Item -LiteralPath $d -Destination "$d.antes_volver_085" -Force }
            }
            Copiar-Verificado $g.FullName $d
        }
    }
    # 3. Historial y avisos
    Write-Host "3. Historial y avisos:"
    foreach ($n in "historial_corridas.csv", "avisos.log") {
        $o = Join-Path $r.Control $n; $d = Join-Path $r.Local $n
        if (-not (Test-Path -LiteralPath $o)) { continue }
        if ((Test-Path -LiteralPath $d) -and $Aplicar) { Copy-Item -LiteralPath $d -Destination "$d.antes_volver_085" -Force; Remove-Item -LiteralPath $d }
        Copiar-Verificado $o $d
    }
    # Antes de desactivar la ruta: cada noche OK de OneDrive debe tener un OK legible en salidas\ (Revision-074 r2)
    if ($Aplicar) {
        foreach ($nn in $nochesOK) {
            if ((Get-EstadoMarcador (Join-Path $oficial "$nn\result.json")) -notlike "OK*") { $problemas += "La noche $nn no quedó con un OK legible en salidas\" }
        }
    }
    if ($problemas) {
        $problemas | ForEach-Object { Write-Host "[REVISAR] $_" }
        Write-Host "NO se quitó la línea del .env ni se restauró el código: resolver lo anterior y volver a correr."
        exit 2
    }
    # 4. Línea del .env
    Write-Host "4. .env:"
    $envFile = Join-Path $PSScriptRoot ".env"
    if ((Test-Path -LiteralPath $envFile) -and (Select-String -LiteralPath $envFile -Pattern '^\s*EMPRESA_DIR_CARTERA_A\s*=' -Quiet)) {
        if ($Aplicar) {
            Copy-Item -LiteralPath $envFile -Destination "$envFile.antes_volver_085" -Force
            # Se conservan la codificación (con o sin BOM) y el fin de línea del .env: Docker lo lee con --env-file
            $b = [System.IO.File]::ReadAllBytes($envFile)
            $bom = ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF)
            $texto = [System.IO.File]::ReadAllText($envFile)
            $sep = if ($texto.Contains("`r`n")) { "`r`n" } else { "`n" }
            $nuevo = @($texto -split "`r?`n" | Where-Object { $_ -notmatch '^\s*EMPRESA_DIR_CARTERA_A\s*=' }) -join $sep
            [System.IO.File]::WriteAllText($envFile, $nuevo, (New-Object System.Text.UTF8Encoding $bom))
        }
        Write-Host "  [$hacer] línea EMPRESA_DIR_CARTERA_A quitada del .env (el resto no se muestra ni cambia)"
    }
}
# 5. Código anterior
if ($SufijoBak) {
    Write-Host "5. Código anterior ($SufijoBak):"
    $lista = @("cartera_a\salida.py", "cartera_a\main.py", "cartera_a\prioridades.py", "correr_modelo_cartera_a.ps1", "correr_nocturno.ps1", "aviso.ps1") |
        ForEach-Object { Join-Path $PSScriptRoot $_ }
    $lista += Join-Path $Evolucion "evolucion_datos.py"
    foreach ($f in $lista) {
        if (-not (Test-Path -LiteralPath "$f$SufijoBak")) { $problemas += "Falta el respaldo $f$SufijoBak"; continue }
        if ($Aplicar) { Copy-Item -LiteralPath "$f$SufijoBak" -Destination $f -Force }
        Write-Host "  [$hacer] $f$SufijoBak → $f"
    }
}
# Variable de entorno que ganaría sobre el .env
foreach ($nivel in "User", "Machine") {
    if ([Environment]::GetEnvironmentVariable("EMPRESA_DIR_CARTERA_A", $nivel)) { $problemas += "EMPRESA_DIR_CARTERA_A está definida a nivel ${nivel}: quitarla a mano" }
}
if ($env:EMPRESA_DIR_CARTERA_A) { $problemas += "EMPRESA_DIR_CARTERA_A está definida en esta sesión de PowerShell" }
Write-Host ""
if ($problemas) { $problemas | ForEach-Object { Write-Host "[REVISAR] $_" }; exit 2 }
Write-Host $(if ($Aplicar) { "Vuelta atrás aplicada." } else { "Simulación: nada cambió. Para aplicar: -Aplicar" })
exit 0
