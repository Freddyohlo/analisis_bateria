@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ==========================================
echo    PUBLICAR EN VERCEL
echo ==========================================
echo.
echo Esta carpeta tiene que tener la base con los datos
echo del ultimo analisis en: datos\baterias.db
echo.

if not exist "datos\baterias.db" (
    echo [ERROR] No encuentro datos\baterias.db
    echo Copiala desde la carpeta del servidor antes de publicar.
    echo.
    pause
    exit /b 1
)

where vercel >nul 2>&1
if errorlevel 1 (
    where npm >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Falta Node.js.
        echo Instalalo desde https://nodejs.org  y volve a ejecutar.
        echo.
        pause
        exit /b 1
    )
    echo Instalando Vercel CLI ^(solo la primera vez^)...
    call npm install -g vercel
)

echo.
echo Publicando...
echo.
call vercel --prod

echo.
echo Listo. Arriba esta la URL publica que podes compartir.
echo.
pause
