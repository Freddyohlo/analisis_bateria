@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "LOG=%~dp0arranque.log"
set "PUERTO=8000"

if exist "puerto.txt" (
    for /f "tokens=*" %%p in ('findstr /r "^[0-9][0-9]*$" "puerto.txt"') do set "PUERTO=%%p"
)

> "%LOG%" echo === Arranque %DATE% %TIME% ===
>> "%LOG%" echo Carpeta: %CD%
>> "%LOG%" echo Puerto: %PUERTO%

echo ==========================================
echo    CONTROL DE BATERIAS
echo ==========================================
echo.

if not exist "app.py" (
    echo [ERROR] Falta app.py en esta carpeta.
    echo Estas ejecutando el .bat desde adentro del ZIP.
    echo Descomprimi el ZIP primero y ejecutalo desde la carpeta extraida.
    >> "%LOG%" echo ERROR: falta app.py
    echo.
    pause
    exit /b 1
)

set "PY="
python --version >nul 2>&1
if not errorlevel 1 set "PY=python"
if not defined PY (
    py -3 --version >nul 2>&1
    if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
    echo [ERROR] No encuentro Python en esta PC.
    echo Instalalo desde python.org/downloads
    echo y tilda "Add Python to PATH".
    >> "%LOG%" echo ERROR: no hay python
    echo.
    pause
    exit /b 1
)

echo Python:
%PY% --version
>> "%LOG%" echo Python:
%PY% --version >> "%LOG%" 2>&1
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno ^(solo la primera vez^)...
    %PY% -m venv .venv >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno. Ver arranque.log
        >> "%LOG%" echo ERROR: fallo venv
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" -c "import flask, waitress" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >> "%LOG%" 2>&1
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt >> "%LOG%" 2>&1
    ".venv\Scripts\python.exe" -c "import flask, waitress" >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] No se pudieron instalar las dependencias.
        echo Revisa que esta PC tenga internet. Detalle en arranque.log
        >> "%LOG%" echo ERROR: fallo pip
        pause
        exit /b 1
    )
)

echo.
echo   Panel en esta PC:  http://localhost:%PUERTO%
echo   Desde la TRF:      http://IP-DE-ESTA-PC:%PUERTO%
echo.
echo   Tu IP es:
ipconfig | findstr /i "IPv4"
echo.
echo   NO CIERRES ESTA VENTANA.
echo   Si dice que el puerto esta ocupado, edita puerto.txt
echo.

".venv\Scripts\python.exe" serve.py >> "%LOG%" 2>&1

echo.
echo ==========================================
echo   El servidor se detuvo.
echo ==========================================
echo.
powershell -NoProfile -Command "Get-Content -Tail 25 '%~dp0arranque.log'" 2>nul
if errorlevel 1 type "%LOG%"
echo.
echo Registro completo: %LOG%
echo.
pause
