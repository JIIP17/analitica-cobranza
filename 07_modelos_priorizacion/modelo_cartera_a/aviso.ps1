<#
aviso.ps1 · Modelo Cartera_A (cartera 57) · avisos a Analista (26-oct-2026)
Lo usan correr_nocturno.ps1 (noche: al 2.º fallo, al 6.º y cuando se recupera) y correr_modelo_cartera_a.ps1 (tarde oficial:
si no escribió). No corre solo. Un aviso:
  1. deja ALERTA_MODELO_CARTERA_A.txt en el Escritorio (se reemplaza con el último aviso; nunca se borra solo);
  2. agrega una línea a salidas\avisos.log (con EMPRESA_DIR_CARTERA_A, en OneDrive\...\_control\avisos.log; TAREA-085);
  3. intenta mostrar una notificación de Windows (si no se puede, sigue sin error).
Nunca detiene la corrida: cualquier problema del aviso se ignora. No lleva datos de clientes ni claves.
#>
function Avisar-Analista([string]$Titulo, [string]$Texto) {
    $marca = (Get-Date).ToString("yyyy-MM-dd HH:mm")
    $control = Join-Path $PSScriptRoot "salidas"
    try {
        if (-not (Get-Command Get-RutasCartera_A -ErrorAction SilentlyContinue)) { . (Join-Path $PSScriptRoot "rutas_cartera_a.ps1") }
        $rv = Get-RutasCartera_A
        if ($rv.Disponible) { $control = $rv.Control } else { $control = $rv.Local }   # nunca crea la carpeta de OneDrive
    } catch { }
    try {
        $escritorio = [Environment]::GetFolderPath("Desktop")
        $contenido = "$marca · $Titulo`r`n`r`n$Texto`r`n`r`nHistorial: " + (Join-Path $control "historial_corridas.csv") +
                     "`r`n(Lo deja el modelo Cartera_A; se reemplaza con cada aviso.)"
        [System.IO.File]::WriteAllText((Join-Path $escritorio "ALERTA_MODELO_CARTERA_A.txt"), $contenido, (New-Object System.Text.UTF8Encoding $true))
    } catch { }
    try {
        $log = Join-Path $control "avisos.log"
        New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null
        Add-Content -Path $log -Value "$marca | $Titulo | $Texto" -Encoding UTF8
    } catch { }
    try {
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $t = [System.Security.SecurityElement]::Escape($Titulo)
        $x = [System.Security.SecurityElement]::Escape($Texto)
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml("<toast><visual><binding template=`"ToastGeneric`"><text>$t</text><text>$x</text></binding></visual></toast>")
        $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
    } catch { }
    Write-Host "[AVISO] $Titulo · $Texto"
}
