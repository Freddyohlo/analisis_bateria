@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno de Python...
    python -m venv .venv || goto :error
    .venv\Scripts\python -m pip install --quiet --upgrade pip
    .venv\Scripts\pip install -r requirements.txt || goto :error
)

echo.
echo   Panel:    http://localhost:8000
echo   Estacion: http://localhost:8000/estacion
echo.
echo   Para cerrar: Ctrl+C
echo.

.venv\Scripts\python serve.py
goto :eof

:error
echo.
echo Error. Verifica que Python 3 este instalado y agregado al PATH.
echo Descargalo de https://www.python.org/downloads/windows/
pause
