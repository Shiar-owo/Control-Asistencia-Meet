param(
    [string]$ListenHost = "127.0.0.1",
    [int]$Puerto = 8000
)

$ErrorActionPreference = "Stop"

$RepoDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$AppPy = Join-Path $RepoDir "app.py"

function Resolver-PythonWindows {
    $candidatos = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try {
            $exePy = (& py -3 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
            if ($exePy) { $candidatos += $exePy.Trim() }
        } catch {}
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        try {
            $exePython = (& python -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
            if ($exePython) { $candidatos += $exePython.Trim() }
        } catch {}
    }
    foreach ($pyExe in $candidatos) {
        if ($pyExe -and (Test-Path $pyExe)) {
            $dir = Split-Path $pyExe -Parent
            $pythonw = Join-Path $dir "pythonw.exe"
            if (Test-Path $pythonw) { return $pythonw }
            return $pyExe
        }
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
$Args = "`"$AppPy`" --host $ListenHost --puerto $Puerto --no-browser --base-dir `"$RepoDir`""

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonBin
$Shortcut.Arguments = $Args
$Shortcut.WorkingDirectory = $RepoDir
$Shortcut.WindowStyle = 7
$Shortcut.Description = "Control de Asistencia - Google Meet (servidor web local)"
$Shortcut.Save()

$Url = "http://${ListenHost}:${Puerto}"
$YaActivo = $false
try {
    $resp = Invoke-RestMethod -Uri "$Url/api/config" -Method Get -TimeoutSec 2
    if ($resp) { $YaActivo = $true }
} catch {
    $YaActivo = $false
}

if (-not $YaActivo) {
    Start-Process -FilePath $PythonBin -ArgumentList $Args -WorkingDirectory $RepoDir -WindowStyle Hidden
    Start-Sleep -Milliseconds 600
}

Write-Host "Inicio automático instalado en: $ShortcutPath" -ForegroundColor Green
Write-Host "Servidor disponible en segundo plano en: $Url" -ForegroundColor Cyan
Write-Host "Para desinstalar y detener el servidor ejecuta:"
Write-Host "  powershell -ExecutionPolicy Bypass -File `"$RepoDir\scripts\desinstalar_servicio_windows.ps1`" -ListenHost $ListenHost -Puerto $Puerto"
