@echo off
rem Doble clic para abrir el digitalizador en Windows.
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  if exist "instalar.bat" (
    echo El programa aun no esta instalado en este PC. Abriendo instalar.bat...
    call instalar.bat
  )
)
if not exist "%PY%" (
  echo No se encontro el entorno del programa. Ejecuta instalar.bat
  pause
  exit /b 1
)
rem Si falta alguna libreria (por ejemplo tras actualizar), se instala.
"%PY%" -c "import digitalizador.web_sic, flask, openpyxl, cv2, fitz, pytesseract" 2>nul
if errorlevel 1 (
  echo Instalando componentes que faltan...
  if exist "paquetes\*.whl" (
    "%PY%" -m pip install -q --disable-pip-version-check --no-index --find-links paquetes -r requirements.txt
  ) else (
    "%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt
  )
)
"%PY%" -m digitalizador web --pagina interconsultas
pause
