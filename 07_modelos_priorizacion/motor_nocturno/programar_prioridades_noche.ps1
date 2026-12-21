<#
programar_prioridades_noche.ps1 · TAREA-067 (Analista, 3-nov-2026) · registra la tarea «Prioridades noche»
Una sola tarea para Cartera_A, Cartera_C y CARTERA_B (correr_prioridades_noche.py): cada 30 minutos todo el día y al iniciar
sesión; el script decide si toca correr (una vez por noche, en fila, con candado y recuperación).
Deshabilita (no borra) «Modelo Cartera_A tarde» (16:15) y «Modelo Cartera_A diario» (20:00–06:00), que reemplaza.
Uso (PowerShell, desde Scripts):   .\programar_prioridades_noche.ps1            · registrar
                                   .\programar_prioridades_noche.ps1 -Revisar   · ver cómo quedaron
                                   .\programar_prioridades_noche.ps1 -Deshacer  · volver a las tareas de Cartera_A de antes
#>
param([switch]$Revisar, [switch]$Deshacer)
$Nombre = "Prioridades noche"
$Viejas = @("Modelo Cartera_A tarde", "Modelo Cartera_A diario")
$Script = Join-Path $PSScriptRoot "correr_prioridades_noche.py"

function Mostrar {
    foreach ($n in @($Nombre) + $Viejas) {
        $x = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
        if (-not $x) { Write-Host ("{0,-22} NO EXISTE" -f $n); continue }
        $i = $x | Get-ScheduledTaskInfo
        Write-Host ("{0,-22} {1} · próxima {2} · última {3} (resultado {4})" -f $n, $x.State, $i.NextRunTime, $i.LastRunTime, $i.LastTaskResult)
    }
}
if ($Revisar) { Mostrar; exit 0 }
if ($Deshacer) {
    Disable-ScheduledTask -TaskName $Nombre -ErrorAction SilentlyContinue | Out-Null
    foreach ($n in $Viejas) { Enable-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue | Out-Null }
    Write-Host "[OK] «$Nombre» deshabilitada y las tareas de Cartera_A de antes habilitadas."; Mostrar; exit 0
}
if (-not (Test-Path $Script)) { Write-Host "[ERROR] No encuentro $Script"; exit 1 }
$py = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = Join-Path (Split-Path (Get-Command python.exe).Source) "pythonw.exe" }
if (-not (Test-Path $py)) { Write-Host "[ERROR] No encuentro pythonw.exe"; exit 1 }

$Ajustes = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -Priority 4 -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
$Usuario = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
$accion = New-ScheduledTaskAction -Execute $py -Argument ("-X utf8 `"{0}`"" -f $Script) -WorkingDirectory $PSScriptRoot
# Todos los días desde las 20:00, cada 30 min durante 24 h, y al iniciar sesión (el domingo el script mira el sábado)
$diario = New-ScheduledTaskTrigger -Daily -At "20:00"
$rep = New-ScheduledTaskTrigger -Once -At "20:00" -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Hours 24)
$diario.Repetition = $rep.Repetition
$sesion = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
Register-ScheduledTask -TaskName $Nombre -Action $accion -Trigger @($diario, $sesion) -Settings $Ajustes -Principal $Usuario -Force | Out-Null
Write-Host "[OK] $Nombre · cada 30 min y al iniciar sesión · $py"
foreach ($n in $Viejas) {
    if (Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue) { Disable-ScheduledTask -TaskName $n | Out-Null; Write-Host "[OK] deshabilitada: $n" }
}
Mostrar
