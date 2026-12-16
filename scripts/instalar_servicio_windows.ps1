param(
    [string]$ListenHost = "127.0.0.1",
    [int]$Puerto = 8000
)

$ErrorActionPreference = "Stop"

$RepoDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path.TrimEnd("\", "/")
$AppPy = Join-Path $RepoDir "app.py"

function Resolver-PythonWindows {
    $intentos = @(
        @{ Cmd = "py"; Args = @("-3") },
        @{ Cmd = "python"; Args = @() },
        @{ Cmd = "python3"; Args = @() }
    )
    foreach ($i in $intentos) {
        if (-not (Get-Command $i.Cmd -ErrorAction SilentlyContinue)) { continue }
        try {
            $salida = & $i.Cmd @($i.Args) -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1
            if ($LASTEXITCODE -ne 0 -or -not $salida) { continue }
            $pyExe = $salida.Trim()
            if ($pyExe -and (Test-Path $pyExe)) {
                $pythonw = Join-Path (Split-Path $pyExe -Parent) "pythonw.exe"
                if (Test-Path $pythonw) { return $pythonw }
                return $pyExe
            }
        } catch {}
    }
    return $null
}

$PythonBin = Resolver-PythonWindows
if (-not $PythonBin) {
    Write-Error "No se encontró Python 3 en el sistema. Instálalo desde https://www.python.org/downloads/ marcando 'Add Python to PATH'."
    exit 1
}

$StartupDir = [Environment]::GetFolderPath("Startup")
if (-not (Test-Path $StartupDir)) {
    New-Item -ItemType Directory -Path $StartupDir -Force | Out-Null
}
$ShortcutPath = Join-Path $StartupDir "ControlAsistenciaMeet.lnk"
$ArgumentosApp = "`"$AppPy`" --host $ListenHost --puerto $Puerto --no-browser --base-dir `"$RepoDir`""

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonBin
$Shortcut.Arguments = $ArgumentosApp
$Shortcut.WorkingDirectory = $RepoDir
$Shortcut.WindowStyle = 7
$Shortcut.Description = "Control de Asistencia - Google Meet (servidor web local)"
$Shortcut.Save()

$HostCliente = if ($ListenHost -eq "0.0.0.0" -or $ListenHost -eq "::") { "127.0.0.1" } else { $ListenHost }
$Url = "http://${HostCliente}:${Puerto}"
$YaActivo = $false
try {
    $resp = Invoke-RestMethod -Uri "$Url/api/config" -Method Get -TimeoutSec 2
    if ($resp) { $YaActivo = $true }
} catch {
    $YaActivo = $false
}

if (-not $YaActivo) {
    Start-Process -FilePath $PythonBin -ArgumentList $ArgumentosApp -WorkingDirectory $RepoDir -WindowStyle Hidden
    $Listo = $false
    for ($n = 0; $n -lt 10 -and -not $Listo; $n++) {
        Start-Sleep -Milliseconds 500
        try {
            $r = Invoke-RestMethod -Uri "$Url/api/config" -Method Get -TimeoutSec 2
            if ($r) { $Listo = $true }
        } catch {}
    }
    if (-not $Listo) {
        Write-Error "El servidor no respondió en $Url tras iniciarlo. Revisa que el puerto esté libre y que Python funcione."
        exit 1
    }
}

Write-Host "Inicio automático instalado en: $ShortcutPath" -ForegroundColor Green
Write-Host "Servidor disponible en segundo plano en: $Url" -ForegroundColor Cyan
Write-Host "Para desinstalar y detener el servidor ejecuta:"
Write-Host "  powershell -ExecutionPolicy Bypass -File `"$RepoDir\scripts\desinstalar_servicio_windows.ps1`" -ListenHost $ListenHost -Puerto $Puerto"
