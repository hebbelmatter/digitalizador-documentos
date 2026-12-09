@echo off
setlocal EnableExtensions
rem Instala el Digitalizador en un PC con Windows, sin internet y sin permisos de administrador.
rem Usa los archivos del kit: instaladores\, tesseract\, tessdata\ y paquetes\.
cd /d "%~dp0"
title Instalacion del Digitalizador
echo ==================================================
echo   Instalacion del Digitalizador de documentos
echo ==================================================
echo.

rem ---------- 1. Python 3.12 (solo para este usuario) ----------
set "PYBASE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PYBASE%" goto python_ok
set "PYINST="
for %%f in ("instaladores\python-3.12*-amd64.exe") do set "PYINST=%%~ff"
if not defined PYINST goto falta_python
echo [1/5] Instalando Python 3.12. Puede tardar 1 a 3 minutos...
"%PYINST%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=0 Include_test=0 Include_doc=0 Shortcuts=0
if not exist "%PYBASE%" goto error_python
:python_ok
echo [1/5] Python 3.12 ............ OK

rem ---------- 2. Tesseract (motor de OCR) ----------
if exist "tesseract\tesseract.exe" goto tesseract_ok
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" goto tesseract_ok
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" goto tesseract_ok
set "TSINST="
for %%f in ("instaladores\tesseract-ocr-w64-setup*.exe") do set "TSINST=%%~ff"
if not defined TSINST goto falta_tesseract
echo [2/5] Se abrira el instalador de Tesseract.
echo       Acepta todo con "Next" y "Install". No hace falta marcar idiomas.
echo       Si pregunta para quien instalar, elige "Only for me".
start "" /wait "%TSINST%"
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" goto tesseract_ok
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" goto tesseract_ok
goto error_tesseract
:tesseract_ok
echo [2/5] Tesseract .............. OK

rem ---------- 3. Idiomas del OCR ----------
if not exist "tessdata\spa.traineddata" goto falta_tessdata
echo [3/5] Idiomas (espanol) ...... OK

rem ---------- 4. Entorno y librerias ----------
set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" (
  "%PY%" -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" 2>nul || rmdir /s /q .venv
)
if not exist "%PY%" "%PYBASE%" -m venv .venv
if not exist "%PY%" goto error_venv
echo [4/5] Instalando librerias (1 a 3 minutos)...
if exist "paquetes\*.whl" (
  "%PY%" -m pip install --disable-pip-version-check -q --no-index --find-links paquetes -r requirements.txt
) else (
  "%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
)
if errorlevel 1 goto error_paquetes
"%PY%" -c "import digitalizador.web_sic, cv2, fitz, openpyxl, pytesseract, flask" || goto error_paquetes
echo [4/5] Librerias .............. OK

rem ---------- 5. Prueba y acceso directo ----------
echo [5/5] Probando el OCR...
"%PY%" -m digitalizador.diagnostico
if errorlevel 1 goto error_diagnostico
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Interconsultas.lnk'); $s.TargetPath='%~dp0iniciar.bat'; $s.WorkingDirectory='%~dp0'; $s.Save()" 2>nul
if errorlevel 1 (
  echo       No se pudo crear el acceso directo. Abre el programa con iniciar.bat
) else (
  echo       Acceso directo "Interconsultas" creado en el Escritorio.
)
echo.
echo ==================================================
echo   Instalacion terminada.
echo   Para usar el programa: doble clic en "Interconsultas"
echo   en el Escritorio, o en iniciar.bat de esta carpeta.
echo ==================================================
pause
exit /b 0

:falta_python
echo No se encontro el instalador de Python en la carpeta "instaladores".
echo Usa la carpeta completa del kit, preparada en el Mac.
goto fin_error
:error_python
echo No se pudo instalar Python. Ejecuta a mano el archivo de la carpeta "instaladores"
echo marcando "Add python.exe to PATH", y luego vuelve a abrir instalar.bat.
goto fin_error
:falta_tesseract
echo No se encontro Tesseract ni su instalador en la carpeta "instaladores".
goto fin_error
:error_tesseract
echo No se encontro Tesseract despues de instalarlo. Si lo instalaste en otra carpeta,
echo copia esa carpeta completa dentro de esta con el nombre "tesseract".
goto fin_error
:falta_tessdata
echo Falta la carpeta "tessdata" con spa.traineddata. Usa la carpeta completa del kit.
goto fin_error
:error_venv
echo No se pudo crear el entorno de Python (.venv).
goto fin_error
:error_paquetes
echo No se pudieron instalar las librerias. Saca una foto de esta ventana.
goto fin_error
:error_diagnostico
echo El OCR no quedo listo. Saca una foto de esta ventana.
goto fin_error
:fin_error
echo.
echo La instalacion NO termino.
pause
exit /b 1
