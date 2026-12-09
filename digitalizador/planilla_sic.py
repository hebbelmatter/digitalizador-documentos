"""Agrega filas a la planilla "INTERCONSULTAS NO PERTINENTES" respetando su formato.

- Busca la fila de encabezados (MES, FECHA SIC, N° DE FOLIO, RUT, NOMBRE, SERVICIO,
  INDICACION PRIORIZADOR, DESTINO, DIGITADO POR) y escribe debajo de la última fila con datos.
- Las indicaciones UOM van a la hoja de mayores de 65 (la que tiene "65" en el nombre);
  el resto, a la primera hoja.
- No repite folios que ya estén en la planilla.
- Copia el estilo (bordes, letra, alineación) de las filas existentes.
"""

from __future__ import annotations

import copy
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

PLANTILLA_VACIA = Path(__file__).parent / "datos" / "plantilla_sic_no_pertinente.xlsx"
DIGITADO_POR = "OCR"
MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO",
         "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]

# Encabezado de la planilla → campo de la interconsulta
COLUMNAS = {
    "MES": "mes",
    "FECHA SIC": "fecha_sic",
    "N DE FOLIO": "folio",
    "RUT": "rut",
    "NOMBRE": "nombre",
    "SERVICIO": "servicio",
    "INDICACION PRIORIZADOR": "indicacion",
    "DESTINO": "destino",
    "DIGITADO POR": "digitado_por",
}


@dataclass
class Resultado:
    agregadas: list[dict] = field(default_factory=list)
    duplicadas: list[dict] = field(default_factory=list)
    por_hoja: dict[str, int] = field(default_factory=dict)


def _clave(texto) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9 ]", "", t.upper().replace("°", " ").replace("º", " ")).strip()


def _clave_encabezado(texto) -> str:
    return re.sub(r"\s+", " ", _clave(texto).replace(" N ", " N ")).strip()


def _encabezado(ws: Worksheet) -> tuple[int, dict[str, int]] | None:
    for fila in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 40)):
        mapa = {}
        for c in fila:
            k = _clave_encabezado(c.value)
            k = re.sub(r"^N DE FOLIO$|^NO DE FOLIO$|^N FOLIO$|^FOLIO$", "N DE FOLIO", k)
            if k in COLUMNAS:
                mapa[COLUMNAS[k]] = c.column
        if len(mapa) >= 5:
            return fila[0].row, mapa
    return None


def _ultima_fila(ws: Worksheet, fila_enc: int, columnas: dict[str, int]) -> int:
    ultima = fila_enc
    for r in range(fila_enc + 1, ws.max_row + 1):
        if any(str(ws.cell(r, c).value or "").strip() for c in columnas.values()):
            ultima = r
    return ultima


def _folios(ws: Worksheet, fila_enc: int, col: int) -> set[str]:
    return {str(ws.cell(r, col).value or "").strip().upper()
            for r in range(fila_enc + 1, ws.max_row + 1) if ws.cell(r, col).value}


def _copiar_estilo(origen, destino) -> None:
    if origen.has_style:
        destino.font = copy.copy(origen.font)
        destino.border = copy.copy(origen.border)
        destino.fill = copy.copy(origen.fill)
        destino.alignment = copy.copy(origen.alignment)
        destino.protection = copy.copy(origen.protection)


def elegir_hoja(wb, indicacion: str, edad: int | None = None) -> Worksheet:
    adultos = next((ws for ws in wb.worksheets if "65" in ws.title), None)
    general = next((ws for ws in wb.worksheets if ws is not adultos), wb.worksheets[0])
    es_adulto_mayor = indicacion.upper() == "UOM" or (not indicacion and edad is not None and edad >= 65)
    return adultos if (es_adulto_mayor and adultos is not None) else general


def mes_actual(hoy: date | None = None) -> str:
    return MESES[(hoy or date.today()).month - 1]


def fila_desde_sic(d: dict, mes: str | None = None) -> dict:
    """Convierte los datos leídos de una interconsulta en los valores de una fila."""
    fecha = d.get("fecha_sic") or ""
    try:
        fecha_valor = datetime.strptime(fecha, "%Y-%m-%d") if fecha else ""
    except ValueError:
        fecha_valor = fecha
    prior = (d.get("priorizador") or "").strip().upper()
    return {
        "mes": mes or mes_actual(),
        "fecha_sic": fecha_valor,
        "folio": d.get("folio", ""),
        "rut": (d.get("rut") or "").replace(".", ""),
        "nombre": d.get("nombre", ""),
        "servicio": d.get("servicio", ""),
        "indicacion": f"CORRESPONDE ATENCION {prior}" if prior else "",
        "destino": d.get("destino", ""),
        "digitado_por": DIGITADO_POR,
        "_priorizador": prior,
        "_edad": d.get("edad"),
        "_archivo": d.get("archivo", ""),
    }


def agregar_a_planilla(planilla: Path | bytes | None, sics: list[dict], mes: str | None = None) -> tuple[bytes, Resultado]:
    """Devuelve (bytes del .xlsx actualizado, resumen). Si planilla es None usa la plantilla vacía."""
    if planilla is None:
        planilla = PLANTILLA_VACIA
    wb = load_workbook(io.BytesIO(planilla) if isinstance(planilla, bytes) else planilla)
    resultado = Resultado()

    existentes: set[str] = set()
    info: dict[str, tuple[int, dict[str, int]]] = {}
    for ws in wb.worksheets:
        enc = _encabezado(ws)
        if enc:
            info[ws.title] = enc
            if "folio" in enc[1]:
                existentes |= _folios(ws, enc[0], enc[1]["folio"])
    if not info:
        raise ValueError("No se encontró la fila de encabezados (MES, FECHA SIC, N° DE FOLIO, RUT…) en la planilla")

    for d in sics:
        fila = fila_desde_sic(d, mes)
        folio = str(fila["folio"]).strip().upper()
        if folio and folio in existentes:
            resultado.duplicadas.append(fila)
            continue
        ws = elegir_hoja(wb, fila["_priorizador"], fila["_edad"])
        if ws.title not in info:
            ws = next(w for w in wb.worksheets if w.title in info)
        fila_enc, columnas = info[ws.title]
        r = _ultima_fila(ws, fila_enc, columnas) + 1
        modelo = r - 1 if r - 1 > fila_enc else None
        for campo, col in columnas.items():
            celda = ws.cell(r, col)
            if modelo:
                _copiar_estilo(ws.cell(modelo, col), celda)
            else:  # primera fila: estilo del encabezado sin negrita
                _copiar_estilo(ws.cell(fila_enc, col), celda)
                f = copy.copy(celda.font)
                f.b = False
                celda.font = f
            celda.value = fila.get(campo, "")
            if campo == "fecha_sic" and isinstance(celda.value, datetime):
                celda.number_format = "dd/mm/yyyy"
        if folio:
            existentes.add(folio)
        resultado.agregadas.append({**fila, "_hoja": ws.title})
        resultado.por_hoja[ws.title] = resultado.por_hoja.get(ws.title, 0) + 1

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), resultado
