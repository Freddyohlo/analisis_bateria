# Arranca el panel solo cuando se enciende la PC.
# Ejecutar una vez, como Administrador, en la carpeta del proyecto:
#   powershell -ExecutionPolicy Bypass -File instalar-tarea.ps1

$ErrorActionPreference = "Stop"
$carpeta = $PSScriptRoot
$python = Join-Path $carpeta ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "Primero ejecuta iniciar.bat una vez, para crear el entorno." -ForegroundColor Yellow
    exit 1
}

$accion = New-ScheduledTaskAction -Execute $python -Argument "serve.py" -WorkingDirectory $carpeta
$disparador = New-ScheduledTaskTrigger -AtStartup
$config = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries

Register-ScheduledTask -TaskName "PanelBaterias" -Action $accion -Trigger $disparador `
    -Settings $config -RunLevel Highest -User "SYSTEM" -Force | Out-Null

Write-Host "Listo. El panel va a arrancar solo al encender la PC." -ForegroundColor Green
Write-Host "Probarlo ahora:  Start-ScheduledTask -TaskName PanelBaterias"
