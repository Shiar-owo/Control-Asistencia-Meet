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

$HostCliente = if ($ListenHost -eq "0.0.0.0" -or $ListenHost -eq "::") { "127.0.0.1" } else { $ListenHost }
$Base = "http://${HostCliente}:${Puerto}"
$Url = "$Base/api/apagar"
try {
    Invoke-RestMethod -Uri $Url -Method Post -Body "{}" -ContentType "application/json" -Headers @{ Origin = $Base } -TimeoutSec 2 | Out-Null
    Write-Host "Servidor detenido ordenadamente en $Base." -ForegroundColor Green
} catch {
    Write-Host "El servidor no estaba en ejecución en $Base."
}
