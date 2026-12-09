"""OCR con Tesseract y generación de PDF buscable."""

from __future__ import annotations

import io
import os
import shutil
from pathlib import Path

import pytesseract
from PIL import Image
from pypdf import PdfReader, PdfWriter

# "spa+eng": el modelo inglés reconoce mejor símbolos como "@" sin perder tildes.
IDIOMA_POR_DEFECTO = "spa+eng"


# Kit de instalación: Tesseract portable y sus idiomas dentro de la carpeta del programa.
CARPETA_PROGRAMA = Path(__file__).resolve().parents[1]
TESSERACT_PORTABLE = CARPETA_PROGRAMA / "tesseract" / "tesseract.exe"
TESSDATA_KIT = CARPETA_PROGRAMA / "tessdata"


def _fijar_tessdata(exe: str) -> None:
    """Elige la carpeta de idiomas: primero la del kit (completa: spa, eng, osd, pdf.ttf);
    si no, la que está junto a tesseract.exe (por si se movió la instalación)."""
    if (TESSDATA_KIT / "spa.traineddata").exists():
        os.environ["TESSDATA_PREFIX"] = str(TESSDATA_KIT)
        return
    tessdata = Path(exe).parent / "tessdata"
    if not os.environ.get("TESSDATA_PREFIX") and tessdata.is_dir():
        os.environ["TESSDATA_PREFIX"] = str(tessdata)


def configurar_tesseract(ruta: str | None = None) -> None:
    """Ubica tesseract.exe: el indicado, el portable del kit, el del PATH o los lugares típicos de Windows."""
    ruta = ruta or os.environ.get("TESSERACT_CMD")
    if not ruta and TESSERACT_PORTABLE.exists():
        ruta = str(TESSERACT_PORTABLE)
    if ruta:
        pytesseract.pytesseract.tesseract_cmd = ruta
        _fijar_tessdata(ruta)
        return
    if shutil.which("tesseract"):
        if (TESSDATA_KIT / "spa.traineddata").exists():
            os.environ["TESSDATA_PREFIX"] = str(TESSDATA_KIT)
        return
    for candidato in (
        # Instalación "solo para mí" del instalador de UB Mannheim
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Tesseract-OCR", "tesseract.exe"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        "/opt/homebrew/bin/tesseract",
        "/usr/local/bin/tesseract",
    ):
        if Path(candidato).exists():
            pytesseract.pytesseract.tesseract_cmd = candidato
            _fijar_tessdata(candidato)
            return


def corregir_orientacion(img: Image.Image) -> Image.Image:
    """Gira páginas que vienen de lado o al revés (90/180/270)."""
    try:
        osd = pytesseract.image_to_osd(img, config="--psm 0", output_type=pytesseract.Output.DICT)
        rot = int(osd.get("rotate", 0))
        if rot and float(osd.get("orientation_conf", 0)) > 2:
            return img.rotate(-rot, expand=True, fillcolor=255)
    except pytesseract.TesseractError:
        pass  # poca información en la página; se deja igual
    return img


def _texto_desde_datos(datos: dict) -> str:
    """Reconstruye el texto por líneas a partir de image_to_data (evita una pasada extra de OCR)."""
    lineas: list[str] = []
    actual, clave_actual = [], None
    for i, palabra in enumerate(datos["text"]):
        if not palabra.strip():
            continue
        clave = (datos["block_num"][i], datos["par_num"][i], datos["line_num"][i])
        if clave != clave_actual:
            if actual:
                lineas.append(" ".join(actual))
            if clave_actual and clave[:2] != clave_actual[:2]:
                lineas.append("")  # nuevo párrafo
            actual, clave_actual = [], clave
        actual.append(palabra)
    if actual:
        lineas.append(" ".join(actual))
    return "\n".join(lineas)


def _pdf_solo_imagen(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PDF", resolution=300)
    return buf.getvalue()


def ocr_pagina(img: Image.Image, idioma: str = IDIOMA_POR_DEFECTO) -> tuple[str, bytes, float, bool]:
    """Devuelve (texto, pdf_de_una_página, confianza_media, pdf_es_buscable)."""
    datos = pytesseract.image_to_data(img, lang=idioma, config="--psm 3", output_type=pytesseract.Output.DICT)
    texto = _texto_desde_datos(datos)
    confs = [float(c) for c, t in zip(datos["conf"], datos["text"]) if t.strip() and float(c) >= 0]
    conf = sum(confs) / len(confs) if confs else 0.0
    try:
        pdf = pytesseract.image_to_pdf_or_hocr(img, lang=idioma, extension="pdf")
        return texto, pdf, conf, True
    except (OSError, pytesseract.TesseractError):
        # Falta pdf.ttf o configs/pdf en tessdata: se guarda el PDF sin capa de texto.
        return texto, _pdf_solo_imagen(img), conf, False


def unir_pdfs(paginas_pdf: list[bytes], destino: Path, titulo: str = "") -> None:
    escritor = PdfWriter()
    for datos in paginas_pdf:
        for pagina in PdfReader(io.BytesIO(datos)).pages:
            escritor.add_page(pagina)
    if titulo:
        escritor.add_metadata({"/Title": titulo, "/Producer": "digitalizador-documentos"})
    escritor.compress_identical_objects()
    with open(destino, "wb") as f:
        escritor.write(f)
