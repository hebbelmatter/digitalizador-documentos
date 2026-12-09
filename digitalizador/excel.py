"""Genera resumen.xlsx a partir de los .json de cada documento procesado.

Hojas:
- Documentos: una fila por archivo procesado.
- Páginas: una fila por página (tipo, RUT, nombre y fechas de cada página).
"""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

COLUMNAS_DOCUMENTOS = [
    ("Procesado", "procesado", 19),
    ("Archivo original", "archivo", 34),
    ("PDF generado", "pdf", 46),
    ("Páginas", "n_paginas", 9),
    ("Conf. OCR", "confianza_ocr", 10),
    ("Tipo principal", "tipo_documento", 20),
    ("Tipos encontrados", "tipos_encontrados", 34),
    ("Nombre", "nombre", 30),
    ("RUT", "rut", 14),
    ("Fecha más antigua", "fecha_min", 14),
    ("Fecha más reciente", "fecha_max", 14),
    ("N° fechas", "n_fechas", 10),
    ("Otros RUT", "otros_ruts", 40),
    ("Correos", "correos", 30),
    ("Teléfonos", "telefonos", 40),
]

COLUMNAS_PAGINAS = [
    ("Archivo", "archivo", 34),
    ("Página", "pagina", 8),
    ("Tipo", "tipo", 20),
    ("RUT", "rut", 14),
    ("Nombre", "nombre", 30),
    ("Fechas", "fechas", 34),
    ("Conf. OCR", "confianza", 10),
    ("Inicio del texto", "extracto", 80),
]

_ENCABEZADO = PatternFill("solid", fgColor="1F5F8B")
_FUENTE_ENC = Font(bold=True, color="FFFFFF")
_BAJA = PatternFill("solid", fgColor="FDE9D9")
_MAX_CELDA = 32000  # límite práctico de Excel por celda


def _texto(valor) -> str | int | float:
    if isinstance(valor, list):
        valor = ", ".join(str(v) for v in valor)
    if isinstance(valor, str) and len(valor) > _MAX_CELDA:
        valor = valor[:_MAX_CELDA] + "…"
    return valor if valor is not None else ""


def _preparar_hoja(ws, columnas) -> None:
    for i, (titulo, _, ancho) in enumerate(columnas, 1):
        c = ws.cell(row=1, column=i, value=titulo)
        c.fill, c.font = _ENCABEZADO, _FUENTE_ENC
        c.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = ancho
    ws.freeze_panes = "A2"


def _cerrar_hoja(ws, columnas) -> None:
    if ws.max_row > 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columnas))}{ws.max_row}"


def leer_metadatos(salida: Path) -> list[dict]:
    datos = []
    for archivo in salida.rglob("*.json"):
        if archivo.name.startswith("."):
            continue
        try:
            meta = json.loads(archivo.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if "sha256" in meta:  # solo los .json que genera este programa
            meta["_pdf"] = archivo.with_suffix(".pdf").relative_to(salida).as_posix()
            datos.append(meta)
    return sorted(datos, key=lambda m: m.get("procesado", ""))


def generar_excel(salida: Path) -> Path:
    destino = salida / "resumen.xlsx"
    wb = Workbook()
    ws_doc = wb.active
    ws_doc.title = "Documentos"
    ws_pag = wb.create_sheet("Páginas")
    _preparar_hoja(ws_doc, COLUMNAS_DOCUMENTOS)
    _preparar_hoja(ws_pag, COLUMNAS_PAGINAS)

    for meta in leer_metadatos(salida):
        archivo = Path(meta.get("archivo_original", "")).name
        fila = {
            **meta,
            "archivo": archivo,
            "pdf": meta["_pdf"],
            "n_paginas": meta.get("paginas") if isinstance(meta.get("paginas"), int) else len(meta.get("paginas", [])),
            "n_fechas": len(meta.get("fechas", [])),
        }
        if isinstance(meta.get("detalle_paginas"), list):
            fila["n_paginas"] = len(meta["detalle_paginas"])
        ws_doc.append([_texto(fila.get(clave)) for _, clave, _ in COLUMNAS_DOCUMENTOS])
        r = ws_doc.max_row
        celda_pdf = ws_doc.cell(row=r, column=3)
        celda_pdf.hyperlink = meta["_pdf"]  # enlace relativo: abre el PDF desde Excel
        celda_pdf.font = Font(color="1F5F8B", underline="single")
        if float(meta.get("confianza_ocr") or 0) < 60:
            ws_doc.cell(row=r, column=5).fill = _BAJA

        for pag in meta.get("detalle_paginas", []):
            ws_pag.append([_texto({**pag, "archivo": archivo}.get(clave)) for _, clave, _ in COLUMNAS_PAGINAS])
            if float(pag.get("confianza") or 0) < 60:
                ws_pag.cell(row=ws_pag.max_row, column=7).fill = _BAJA

    for ws in (ws_doc, ws_pag):
        for fila in ws.iter_rows(min_row=2):
            for c in fila:
                c.alignment = Alignment(vertical="top", wrap_text=False)
    _cerrar_hoja(ws_doc, COLUMNAS_DOCUMENTOS)
    _cerrar_hoja(ws_pag, COLUMNAS_PAGINAS)

    temporal = destino.with_suffix(".tmp.xlsx")
    wb.save(temporal)
    try:
        temporal.replace(destino)
    except PermissionError:
        # El Excel está abierto en este momento: se guarda con otro nombre.
        destino = salida / "resumen (nuevo).xlsx"
        temporal.replace(destino)
    return destino
