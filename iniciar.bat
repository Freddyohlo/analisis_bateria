@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "LOG=%~dp0arranque.log"

> "%LOG%" echo === Arranque %DATE% %TIME% ===
>> "%LOG%" echo Carpeta: %CD%
>> "%LOG%" echo.

echo ==========================================
echo    CONTROL DE BATERIAS - ARRANQUE
echo ==========================================
echo.
echo Carpeta: %CD%
echo.

if not exist "app.py" (
    echo [ERROR] Falta app.py en esta carpeta.
    echo Estas ejecutando el .bat desde adentro del ZIP.
    echo Descomprimi el ZIP primero y ejecutalo desde la carpeta extraida.
    >> "%LOG%" echo ERROR: falta app.py, se ejecuto desde el ZIP
    echo.
    pause
    exit /b 1
)

REM ---- buscar Python ----
set "PY="
python --version >nul 2>&1
if not errorlevel 1 set "PY=python"
if not defined PY (
    py -3 --version >nul 2>&1
    if not errorlevel 1 set "PY=py -3"
)

if not defined PY (
    echo [ERROR] No encuentro Python en esta PC.
    echo.
    echo   1. Entra a https://www.python.org/downloads/
    echo   2. Descarga Python 3 para Windows
    echo   3. Al instalar, TILDA la casilla "Add Python to PATH"
    echo   4. Volve a ejecutar iniciar.bat
    echo.
    >> "%LOG%" echo ERROR: no se encontro python ni py
    pause
    exit /b 1
)

echo Python encontrado:
%PY% --version
>> "%LOG%" echo Python:
%PY% --version >> "%LOG%" 2>&1
echo.

REM ---- entorno ----
if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno de Python ^(solo la primera vez^)...
    %PY% -m venv .venv >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno. Ver arranque.log
        >> "%LOG%" echo ERROR: fallo la creacion del venv
        echo.
        pause
        exit /b 1
    )
)

REM ---- dependencias ----
".venv\Scripts\python.exe" -c "import flask, waitress" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >> "%LOG%" 2>&1
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt >> "%LOG%" 2>&1
    ".venv\Scripts\python.exe" -c "import flask, waitress" >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] No se pudieron instalar las dependencias.
        echo Revisa que esta PC tenga internet y mira arranque.log
        >> "%LOG%" echo ERROR: fallo pip install
        echo.
        pause
        exit /b 1
    )
)

echo.
echo   ============================================
echo    Servidor andando. NO CIERRES ESTA VENTANA.
echo   ============================================
echo.
echo    En esta PC:      http://localhost:8000
echo    Desde la TRF:    http://IP-DE-ESTA-PC:8000
echo.
echo    Tu IP es:
ipconfig | findstr /i "IPv4"
echo.
echo    Para detenerlo: cerra esta ventana o Ctrl+C
echo.

".venv\Scripts\python.exe" serve.py >> "%LOG%" 2>&1

echo.
echo ==========================================
echo   El servidor se detuvo.
echo ==========================================
echo Ultimas lineas del registro:
echo.
powershell -NoProfile -Command "Get-Content -Tail 25 '%~dp0arranque.log'" 2>nul
if errorlevel 1 type "%LOG%"
echo.
echo Si ves un error arriba, mandalo para revisarlo.
echo El registro completo esta en: %LOG%
echo.
pause
