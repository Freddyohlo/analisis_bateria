@echo off
setlocal
cd /d "%~dp0"
set "PUERTO=8000"

if exist "puerto.txt" (
    for /f "tokens=*" %%p in ('findstr /r "^[0-9][0-9]*$" "puerto.txt"') do set "PUERTO=%%p"
)

echo Abriendo el puerto %PUERTO% en el Firewall de Windows...
echo (necesita permisos de administrador)
echo.

netsh advfirewall firewall delete rule name="Panel baterias" >nul 2>&1
netsh advfirewall firewall add rule name="Panel baterias" dir=in action=allow protocol=TCP localport=%PUERTO%

if errorlevel 1 (
    echo.
    echo [ERROR] No se pudo. Clic derecho en este archivo y elegi
    echo         "Ejecutar como administrador".
) else (
    echo.
    echo Listo: el puerto %PUERTO% quedo abierto para la red local.
)

echo.
pause
