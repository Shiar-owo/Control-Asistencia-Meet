param(
    [string]$ListenHost = "127.0.0.1",
    [int]$Puerto = 8000
)

$ErrorActionPreference = "Stop"

$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "ControlAsistenciaMeet.lnk"

if (Test-Path $ShortcutPath) {
    Remove-Item -Path $ShortcutPath -Force
    Write-Host "Acceso directo de inicio automático eliminado: $ShortcutPath" -ForegroundColor Green
} else {
    Write-Host "No había acceso directo de inicio automático instalado."
}

$Url = "http://${ListenHost}:${Puerto}/api/apagar"
try {
    Invoke-RestMethod -Uri $Url -Method Post -Body "{}" -ContentType "application/json" -TimeoutSec 2 | Out-Null
    Write-Host "Servidor detenido ordenadamente en http://${ListenHost}:${Puerto}." -ForegroundColor Green
} catch {
    Write-Host "El servidor no estaba en ejecución en http://${ListenHost}:${Puerto}."
}
