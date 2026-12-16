@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -3 "%~dp0app.py" %*
    goto :fin
)

where python >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    python "%~dp0app.py" %*
    goto :fin
)

where python3 >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    python3 "%~dp0app.py" %*
    goto :fin
)

echo.
echo [Error] No se encontro Python 3 en el sistema.
echo Descarga Python 3.7 o superior desde https://www.python.org/downloads/
echo (Asegurate de marcar "Add Python to PATH" al instalar).
echo.
pause
exit /b 1

:fin
set EXIT_CODE=%ERRORLEVEL%
if %EXIT_CODE% NEQ 0 (
    echo.
    echo El servidor se detuvo o el puerto ya esta en uso (codigo %EXIT_CODE%).
    pause
    exit /b %EXIT_CODE%
)
