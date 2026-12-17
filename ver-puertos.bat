@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PUERTO=8000"

if exist "puerto.txt" (
    for /f "tokens=*" %%p in ('findstr /r "^[0-9][0-9]*$" "puerto.txt"') do set "PUERTO=%%p"
)

echo ============================================================
echo   PUERTOS OCUPADOS EN ESTA PC (con el programa que los usa)
echo ============================================================
powershell -NoProfile -Command "Get-NetTCPConnection -State Listen | Sort-Object LocalPort | Select-Object LocalPort, @{n='Programa';e={(Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName}} | Format-Table -AutoSize"

echo.
echo ============================================================
echo   TU PUERTO CONFIGURADO: %PUERTO%
echo ============================================================
powershell -NoProfile -Command "$p=%PUERTO%; $c=Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue; if ($c) { Write-Host ('OCUPADO por: ' + (Get-Process -Id $c[0].OwningProcess -ErrorAction SilentlyContinue).ProcessName) -ForegroundColor Red } else { Write-Host 'LIBRE - podes usarlo' -ForegroundColor Green }"

echo.
echo ============================================================
echo   PUERTOS LIBRES ENTRE 8000 Y 8010
echo ============================================================
powershell -NoProfile -Command "8000..8010 | ForEach-Object { if (Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue) { Write-Host ('  ' + $_ + ' ocupado') } else { Write-Host ('  ' + $_ + ' LIBRE') -ForegroundColor Green } }"

echo.
echo Si %PUERTO% esta ocupado, abri puerto.txt, elegi un numero LIBRE
echo de la lista de arriba y guardalo.
echo.
pause
