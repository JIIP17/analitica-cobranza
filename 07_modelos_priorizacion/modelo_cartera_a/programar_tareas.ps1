<#
programar_tareas.ps1 · Modelo Cartera_A (cartera 57) · crea o actualiza las 2 tareas del Programador de tareas de Windows.

Uso (PowerShell, desde cualquier carpeta):
  & "<ruta>\app_modelo_cartera_a\programar_tareas.ps1"            # crea/actualiza las dos tareas
  & "<ruta>\app_modelo_cartera_a\programar_tareas.ps1" -Revisar   # solo muestra cómo están, no cambia nada

Por qué existe (21-oct-2026): Windows crea toda tarea nueva con «Iniciar solo si el equipo está conectado a la
corriente alterna» y «Detener si el equipo empieza a usar la batería» marcadas. La noche del 20-oct la laptop no estaba
disponible a las 23:00 y al día siguiente el arranque pendiente fue rechazado (resultado 0x800710E0 = 2147946720).
Este script deja las tareas con: corre con batería, no se detiene al pasar a batería, y si se perdió la hora corre
apenas se pueda. Usa la ruta donde está guardado ($PSScriptRoot), así sirve igual en otra laptop.

Tareas (desde el 22-oct-2026 ordena el modelo XGBoost v2; el puntaje simple queda como comparativo en prioridad_reglas):
  Modelo Cartera_A tarde   16:15  -Modo oficial -Turno tarde -EscribirObligacion  (corte 16:00; escribe P1–P4/Score)
  Modelo Cartera_A diario  ventana 20:00–06:00 (cada 30 min y al iniciar sesión) → correr_nocturno.ps1: corre la noche
                        UNA vez apenas la laptop esté prendida en la ventana (corte 23:59:59; solo archivos). Desde 24-oct-2026.
Corren con el usuario actual y solo con la sesión iniciada (Docker Desktop vive en la sesión del usuario).
Desde el 26-oct-2026 las dos corren de lunes a sábado (Analista: el domingo nadie gestiona). Si se pierde la del sábado, Windows
la recupera al prender la laptop; la noche del domingo no corre (correr_nocturno.ps1 mira el sábado).
#>
param([switch]$Revisar)

$Script = Join-Path $PSScriptRoot "correr_modelo_cartera_a.ps1"
$Nocturno = Join-Path $PSScriptRoot "correr_nocturno.ps1"
$Tareas = @(
    @{ Nombre = "Modelo Cartera_A tarde";  Hora = "16:15"; Script = $Script;   Args = "-Modo oficial -Turno tarde -EscribirObligacion -Puntaje modelo"; Ventana = $false },
    @{ Nombre = "Modelo Cartera_A diario"; Hora = "20:00"; Script = $Nocturno; Args = ""; Ventana = $true }
)

function Mostrar {
    foreach ($t in $Tareas) {
        $x = Get-ScheduledTask -TaskName $t.Nombre -ErrorAction SilentlyContinue
        if (-not $x) { Write-Host ("{0,-22} NO EXISTE" -f $t.Nombre); continue }
        $i = $x | Get-ScheduledTaskInfo
        Write-Host ("{0,-22} próxima {1} · última {2} (resultado {3}) · solo con corriente: {4} · se detiene con batería: {5} · recupera si se pierde: {6}" -f `
            $t.Nombre, $i.NextRunTime, $i.LastRunTime, $i.LastTaskResult,
            $x.Settings.DisallowStartIfOnBatteries, $x.Settings.StopIfGoingOnBatteries, $x.Settings.StartWhenAvailable)
    }
}

if ($Revisar) { Mostrar; exit 0 }

foreach ($f in @($Script, $Nocturno)) { if (-not (Test-Path $f)) { Write-Host "[ERROR] No encuentro $f"; exit 1 } }

$Ajustes = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$Usuario = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive

foreach ($t in $Tareas) {
    $accion = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument ("-NoProfile -ExecutionPolicy Bypass -File `"{0}`" {1}" -f $t.Script, $t.Args).Trim() -WorkingDirectory $PSScriptRoot
    # Lunes a sábado (Analista, 26-oct-2026: el domingo no se gestiona); si se pierde la del sábado, Windows la recupera al prender
    $hora = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday, Saturday -At $t.Hora
    $disparadores = @($hora)
    if ($t.Ventana) {
        # Repite cada 30 min durante 10 h (20:00 → 06:00) y además al iniciar sesión; el script decide si toca correr
        $rep = New-ScheduledTaskTrigger -Once -At $t.Hora -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Hours 10)
        $hora.Repetition = $rep.Repetition
        $disparadores = @($hora, (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"))
    }
    Register-ScheduledTask -TaskName $t.Nombre -Action $accion -Trigger $disparadores -Settings $Ajustes -Principal $Usuario -Force | Out-Null
    Write-Host ("[OK] {0} {1} · lunes a sábado" -f $t.Nombre, $(if ($t.Ventana) { "ventana 20:00–06:00 (cada 30 min y al iniciar sesión)" } else { "a las " + $t.Hora }))
}
Mostrar
