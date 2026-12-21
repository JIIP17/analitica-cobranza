<#
comun.ps1 · Base HT (bd_historico) · funciones que usan instalar_base_ht.ps1 y cargar_ivr.ps1 (ANALISIS-015, Equipo, 26-oct-2026).
No se corre solo.
#>
$Contenedor = "bd_historico-mysql"

function Abrir-Docker {
    # Si Docker Desktop está cerrado, lo abre y espera hasta 3 minutos (misma lógica que el modelo, con la ruta por usuario)
    docker info *> $null
    if ($LASTEXITCODE -eq 0) { return $true }
    $exe = @("$env:ProgramFiles\Docker\Docker\Docker Desktop.exe", "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe",
             "$env:LOCALAPPDATA\Docker\Docker Desktop.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $exe) { return $false }
    Write-Host "Docker no está corriendo: abriendo Docker Desktop y esperando hasta 3 minutos..."
    Start-Process -FilePath $exe | Out-Null
    $limite = (Get-Date).AddMinutes(3)
    do { Start-Sleep -Seconds 10; docker info *> $null } while ($LASTEXITCODE -ne 0 -and (Get-Date) -lt $limite)
    return ($LASTEXITCODE -eq 0)
}

function Compose {
    # docker compose con esta carpeta como proyecto (lee docker-compose.yml y .env de aquí)
    & docker compose --project-directory $PSScriptRoot -f (Join-Path $PSScriptRoot "docker-compose.yml") @args
}

function Esperar-MySql([int]$Minutos = 3) {
    $limite = (Get-Date).AddMinutes($Minutos)
    do {
        $estado = docker inspect -f "{{.State.Health.Status}}" $Contenedor 2>$null
        if ($estado -eq "healthy") { return $true }
        Start-Sleep -Seconds 5
    } while ((Get-Date) -lt $limite)
    return $false
}

function MySql-Root([string]$Sql) {
    # Ejecuta SQL como root dentro del contenedor. El SQL entra por la entrada estándar (no queda en la línea de comandos)
    # y la clave la toma el contenedor de su propia variable MYSQL_ROOT_PASSWORD.
    $OutputEncoding = New-Object System.Text.UTF8Encoding $false
    $Sql | docker exec -i $Contenedor sh -c 'MYSQL_PWD=$MYSQL_ROOT_PASSWORD exec mysql -uroot --default-character-set=utf8mb4 -N -B'
}

function MySql-Archivo([string]$Ruta) {
    # Copia un .sql al contenedor y lo ejecuta como root (así los acentos no pasan por la consola)
    $nombre = "/tmp/" + [System.IO.Path]::GetFileName($Ruta)
    docker cp $Ruta "${Contenedor}:$nombre" | Out-Null
    if ($LASTEXITCODE -ne 0) { return $false }
    docker exec $Contenedor sh -c "MYSQL_PWD=`$MYSQL_ROOT_PASSWORD mysql -uroot --default-character-set=utf8mb4 < $nombre && rm -f $nombre"
    return ($LASTEXITCODE -eq 0)
}

function Leer-Env([string]$Ruta) {
    $v = @{}
    if (Test-Path $Ruta) {
        foreach ($l in [System.IO.File]::ReadAllLines($Ruta)) {
            if ($l -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') { $v[$Matches[1]] = $Matches[2].Trim() }
        }
    }
    return $v
}

function Clave-Nueva([int]$Largo = 28) {
    # Aleatoria criptográfica; solo letras y números (para no tener problemas de comillas en ninguna consola)
    $b = New-Object byte[] 64
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return (([Convert]::ToBase64String($b)) -replace '[^A-Za-z0-9]', '').Substring(0, $Largo)
}

function Escribir-Utf8([string]$Ruta, [string]$Texto) {
    [System.IO.File]::WriteAllText($Ruta, $Texto, (New-Object System.Text.UTF8Encoding $false))
}
