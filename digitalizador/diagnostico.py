"""Revisa que todo esté listo para leer documentos: python -m digitalizador.diagnostico"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytesseract

from . import ocr

NECESARIOS = ["spa", "eng"]


def main() -> int:
    ocr.configurar_tesseract()
    ok = True
    print(f"Python: {sys.version.split()[0]}  ({sys.executable})")
    print(f"Tesseract: {pytesseract.pytesseract.tesseract_cmd}")
    try:
        print(f"  versión {pytesseract.get_tesseract_version()}")
    except Exception as e:
        print(f"  ✗ No se pudo ejecutar Tesseract: {e}")
        return 1
    carpeta = os.environ.get("TESSDATA_PREFIX", "(la de la instalación de Tesseract)")
    print(f"Idiomas en: {carpeta}")
    try:
        idiomas = pytesseract.get_languages(config="")
    except Exception as e:
        idiomas = []
        print(f"  ✗ No se pudieron listar los idiomas: {e}")
    for idioma in NECESARIOS:
        presente = idioma in idiomas
        ok &= presente
        print(f"  {'✓' if presente else '✗ falta'} {idioma}")
    if "osd" not in idiomas:
        print("  (sin 'osd': no se corregirán páginas giradas, el resto funciona)")
    prefijo = os.environ.get("TESSDATA_PREFIX")
    if prefijo:
        fuente = (Path(prefijo) / "pdf.ttf").exists()
        print(f"  {'✓' if fuente else '⚠ falta'} pdf.ttf (para PDF con texto seleccionable)")
    print("\nTodo listo." if ok else "\n✗ Falta algo: revisa los puntos marcados con ✗.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
