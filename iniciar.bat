@echo off
rem Doble clic para abrir el digitalizador en Windows.
cd /d "%~dp0"
rem Se usa .venv\Scripts\python.exe directamente: sigue funcionando si se mueve la carpeta.
set "PY=%~dp0.venv\Scripts\python.exe"
"%PY%" -c "import digitalizador, flask" 2>nul
if errorlevel 1 (
  echo Preparando el programa ^(solo la primera vez o si se movio la carpeta^)...
  if exist .venv rmdir /s /q .venv
  py -3 -m venv .venv || python -m venv .venv
  "%PY%" -m pip install --upgrade pip
)
rem Instala lo que falte tras una actualizacion (rapido si ya esta todo).
"%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt
"%PY%" -m digitalizador web --pagina interconsultas
pause
