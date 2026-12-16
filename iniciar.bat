@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"

set "PYCMD="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYCMD=py -3"
if not defined PYCMD (
    python -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PYCMD=python"
)
if not defined PYCMD (
    python3 -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PYCMD=python3"
)

if not defined PYCMD (
    echo.
    echo [Error] Python no encontrado. No se encontro un Python 3 funcional en el sistema.
    echo Descarga Python 3.7 o superior desde https://www.python.org/downloads/
    echo (Asegurate de marcar "Add Python to PATH" al instalar).
    echo.
    pause
    popd
    exit /b 1
)

%PYCMD% "%~dp0app.py" %*
set "EXIT_CODE=%ERRORLEVEL%"
popd
if not "%EXIT_CODE%"=="0" (
    echo.
    echo El servidor se detuvo con error o el puerto ya esta en uso (codigo %EXIT_CODE%).
    pause
    exit /b %EXIT_CODE%
)
exit /b 0
