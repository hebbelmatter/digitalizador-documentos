#!/bin/bash
# Arma en el Escritorio del Mac la carpeta "kit_digitalizador" para instalar el programa
# en un PC con Windows SIN internet y SIN permisos de administrador.
#
# Uso (desde la carpeta del proyecto, en la Terminal del Mac):
#     bash herramientas/preparar_kit_windows.sh
#
# Descarga: instalador de Python 3.12 para Windows, Tesseract (portable, extraído del
# instalador oficial de UB Mannheim), idiomas español/inglés, y todas las librerías
# de Python compiladas para Windows. Luego copia el programa y lo comprime en un zip.
set -euo pipefail

PY_VERSION="3.12.10"
CARPETA_PROYECTO="$(cd "$(dirname "$0")/.." && pwd)"
KIT="$HOME/Desktop/kit_digitalizador"
DESTINO="$KIT/digitalizador-documentos"

paso() { printf "\n\033[1m%s\033[0m\n" "$1"; }
error() { printf "\n\033[31m✗ %s\033[0m\n" "$1"; exit 1; }
descargar() {  # url destino
  curl -fL --retry 3 --progress-bar -o "$2" "$1" || error "No se pudo descargar $1"
}

command -v python3 >/dev/null || error "Falta python3. Instálalo con: brew install python"
command -v git >/dev/null || error "Falta git."

paso "1/6 Copiando el programa (versión actual de la carpeta)"
rm -rf "$KIT"
mkdir -p "$DESTINO"
cd "$CARPETA_PROYECTO"
git archive --format=tar HEAD | tar -x -C "$DESTINO"
if ! git diff --quiet HEAD -- . 2>/dev/null; then
  echo "  (aviso: hay cambios sin commit en la carpeta; el kit usa la última versión con commit)"
fi
mkdir -p "$DESTINO/instaladores" "$DESTINO/paquetes" "$DESTINO/tessdata/configs"

paso "2/6 Python $PY_VERSION para Windows"
descargar "https://www.python.org/ftp/python/$PY_VERSION/python-$PY_VERSION-amd64.exe" \
  "$DESTINO/instaladores/python-$PY_VERSION-amd64.exe"

paso "3/6 Tesseract para Windows (UB Mannheim)"
URL_TESS="$(curl -fsSL https://api.github.com/repos/UB-Mannheim/tesseract/releases/latest | python3 -c '
import json, sys
assets = json.load(sys.stdin).get("assets", [])
print(next((a["browser_download_url"] for a in assets if "w64-setup" in a["name"] and a["name"].endswith(".exe")), ""))
' || true)"
[ -n "$URL_TESS" ] || error "No se encontró el instalador de Tesseract. Descárgalo a mano desde https://github.com/UB-Mannheim/tesseract/releases y déjalo en $DESTINO/instaladores/"
INST_TESS="$DESTINO/instaladores/$(basename "$URL_TESS")"
descargar "$URL_TESS" "$INST_TESS"

SIETEZIP="$(command -v 7zz || command -v 7z || true)"
if [ -z "$SIETEZIP" ] && command -v brew >/dev/null; then
  echo "  Instalando 7-Zip (sirve para dejar Tesseract portable, sin instalar)..."
  brew install sevenzip >/dev/null && SIETEZIP="$(command -v 7zz || true)"
fi
if [ -n "$SIETEZIP" ]; then
  "$SIETEZIP" x -y -o"$DESTINO/tesseract" "$INST_TESS" >/dev/null || true
  rm -rf "$DESTINO/tesseract/\$PLUGINSDIR" "$DESTINO/tesseract/\$TEMP" "$DESTINO/tesseract/uninstall.exe" 2>/dev/null || true
  if [ -f "$DESTINO/tesseract/tesseract.exe" ]; then
    echo "  ✓ Tesseract portable listo (no hay que instalarlo en Windows)"
  else
    rm -rf "$DESTINO/tesseract"
    echo "  (no se pudo extraer: en Windows se abrirá el instalador de Tesseract)"
  fi
else
  echo "  (sin 7-Zip: en Windows se abrirá el instalador de Tesseract)"
fi

paso "4/6 Idiomas del OCR (español, inglés, orientación) y archivos para PDF"
for idioma in spa eng; do
  descargar "https://github.com/tesseract-ocr/tessdata_fast/raw/main/$idioma.traineddata" "$DESTINO/tessdata/$idioma.traineddata"
done
descargar "https://github.com/tesseract-ocr/tessdata/raw/main/osd.traineddata" "$DESTINO/tessdata/osd.traineddata"
descargar "https://github.com/tesseract-ocr/tesseract/raw/main/tessdata/pdf.ttf" "$DESTINO/tessdata/pdf.ttf"
printf "tessedit_create_pdf 1\n" > "$DESTINO/tessdata/configs/pdf"
printf "tessedit_create_txt 1\n" > "$DESTINO/tessdata/configs/txt"
printf "tessedit_create_tsv 1\n" > "$DESTINO/tessdata/configs/tsv"
printf "tessedit_create_hocr 1\nhocr_font_info 0\n" > "$DESTINO/tessdata/configs/hocr"

paso "5/6 Librerías de Python para Windows (puede tardar unos minutos)"
python3 -m pip download --disable-pip-version-check -q \
  -r "$DESTINO/requirements.txt" \
  --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 \
  -d "$DESTINO/paquetes" || error "No se pudieron descargar las librerías. Revisa la conexión y vuelve a intentar."
echo "  ✓ $(ls "$DESTINO/paquetes" | wc -l | tr -d ' ') paquetes"

paso "6/6 Comprimiendo"
cd "$KIT"
rm -f kit_digitalizador.zip
zip -qr kit_digitalizador.zip digitalizador-documentos
echo "  ✓ $(du -h kit_digitalizador.zip | cut -f1)  $KIT/kit_digitalizador.zip"

printf "\n\033[32mListo.\033[0m Copia kit_digitalizador.zip (o la carpeta digitalizador-documentos) a un pendrive.\n"
printf "En el PC con Windows: descomprímelo y haz doble clic en instalar.bat\n"
open "$KIT" 2>/dev/null || true
