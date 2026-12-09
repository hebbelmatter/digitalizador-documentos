"""Flujo completo: cargar → limpiar → OCR → PDF buscable → extracción → archivos de salida."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import cargar, extraccion, limpieza, ocr
from .excel import generar_excel

COLUMNAS_CSV = [
    "procesado", "archivo_original", "carpeta", "pdf", "paginas", "confianza_ocr",
    "tipo_documento", "nombre", "rut", "fecha_min", "fecha_max", "n_fechas", "otros_ruts",
]
REGISTRO = ".procesados.json"

Progreso = Callable[[str], None]


@dataclass
class Opciones:
    idioma: str = ocr.IDIOMA_POR_DEFECTO
    dpi: int = 300
    limpiar: bool = True
    recortar: bool = True
    agrupar_por_rut: bool = True
    postulante: str | None = None
    copiar_original: bool = False
    forzar: bool = False
    excel: bool = True


def _hash(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _nombre_seguro(texto: str) -> str:
    texto = re.sub(r"[^\w.\- ]", "", texto, flags=re.UNICODE).strip().replace(" ", "_")
    return texto[:80] or "documento"


def _cargar_registro(salida: Path) -> dict:
    archivo = salida / REGISTRO
    if archivo.exists():
        try:
            return json.loads(archivo.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _guardar_registro(salida: Path, registro: dict) -> None:
    (salida / REGISTRO).write_text(json.dumps(registro, indent=1, ensure_ascii=False), encoding="utf-8")


def _agregar_csv(salida: Path, fila: dict) -> None:
    archivo = salida / "resumen.csv"
    if archivo.exists():
        with open(archivo, encoding="utf-8-sig") as f:
            encabezado = f.readline().strip().split(";")
        if encabezado != COLUMNAS_CSV:  # CSV de una versión anterior: se aparta
            archivo.replace(salida / f"resumen_anterior_{datetime.now():%Y%m%d%H%M%S}.csv")
    nuevo = not archivo.exists()
    # utf-8-sig y ";" para que Excel en español lo abra en columnas y con tildes.
    with open(archivo, "a", newline="", encoding="utf-8-sig" if nuevo else "utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS_CSV, delimiter=";", extrasaction="ignore")
        if nuevo:
            w.writeheader()
        w.writerow(fila)


def actualizar_excel(salida: Path, progreso: Progreso = lambda _m: None) -> None:
    try:
        destino = generar_excel(salida)
        progreso(f"Excel actualizado: {destino.name}")
    except Exception as e:  # el Excel no debe impedir guardar los resultados
        progreso(f"  ⚠ No se pudo actualizar el Excel: {e}")


def procesar_archivo(
    ruta: Path,
    salida: Path,
    opciones: Opciones,
    progreso: Progreso = lambda _m: None,
    actualizar_resumen: bool = True,
) -> dict | None:
    """Procesa un documento. Devuelve la fila de resumen, o None si ya estaba procesado."""
    salida.mkdir(parents=True, exist_ok=True)
    registro = _cargar_registro(salida)
    huella = _hash(ruta)
    if huella in registro and not opciones.forzar:
        progreso(f"Ya procesado, se omite: {ruta.name}")
        return None

    progreso(f"Leyendo {ruta.name}")
    paginas = cargar.cargar_paginas(ruta, dpi=opciones.dpi)
    total = len(paginas)

    textos, pdfs, confs, buscable = [], [], [], True
    inicio = time.time()
    for i, pagina in enumerate(paginas, 1):
        restante = ""
        if i > 1:
            seg = (time.time() - inicio) / (i - 1) * (total - i + 1)
            restante = f" · quedan ~{int(seg // 60)} min {int(seg % 60)} s"
        progreso(f"Página {i} de {total}{restante}")
        if opciones.limpiar:
            pagina = limpieza.limpiar_pagina(pagina, recortar=opciones.recortar)
        pagina = ocr.corregir_orientacion(pagina)
        texto, pdf, conf, es_buscable = ocr.ocr_pagina(pagina, idioma=opciones.idioma)
        textos.append(texto)
        pdfs.append(pdf)
        confs.append(conf)
        buscable = buscable and es_buscable
        paginas[i - 1] = None  # libera memoria en PDF largos

    datos = extraccion.extraer_documento(textos, confs)
    texto_total = "\n\n".join(f"--- Página {i} ---\n{t.strip()}" for i, t in enumerate(textos, 1))

    # Carpeta de destino: nombre indicado, RUT más frecuente o "sin_identificar".
    if opciones.postulante:
        carpeta = _nombre_seguro(opciones.postulante)
    elif opciones.agrupar_por_rut:
        carpeta = datos.rut.replace(".", "") if datos.rut else "sin_identificar"
    else:
        carpeta = ""
    destino = salida / carpeta if carpeta else salida
    destino.mkdir(parents=True, exist_ok=True)

    base = _nombre_seguro(ruta.stem)
    pdf_destino = destino / f"{base}.pdf"
    n = 2
    while pdf_destino.exists() and not opciones.forzar:
        pdf_destino = destino / f"{base}_{n}.pdf"
        n += 1
    base = pdf_destino.stem

    progreso("Guardando PDF")
    ocr.unir_pdfs(pdfs, pdf_destino, titulo=f"{datos.tipo_documento} {datos.nombre}".strip())
    (destino / f"{base}.txt").write_text(texto_total, encoding="utf-8")

    resumen = datos.como_dict()
    detalle = resumen.pop("paginas")
    meta = {
        "archivo_original": str(ruta),
        "sha256": huella,
        "procesado": datetime.now().isoformat(timespec="seconds"),
        "paginas": total,
        "pdf_buscable": buscable,
        "confianza_ocr": round(sum(confs) / len(confs), 1) if confs else 0,
        **resumen,
        "detalle_paginas": detalle,
    }
    (destino / f"{base}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    if opciones.copiar_original:
        originales = destino / "originales"
        originales.mkdir(exist_ok=True)
        shutil.copy2(ruta, originales / ruta.name)

    fila = {
        "procesado": meta["procesado"],
        "archivo_original": ruta.name,
        "carpeta": carpeta,
        "pdf": pdf_destino.relative_to(salida).as_posix(),
        "paginas": total,
        "confianza_ocr": meta["confianza_ocr"],
        "tipo_documento": datos.tipo_documento,
        "nombre": datos.nombre,
        "rut": datos.rut,
        "fecha_min": datos.fecha_min,
        "fecha_max": datos.fecha_max,
        "n_fechas": len(datos.fechas),
        "otros_ruts": len(datos.otros_ruts),
    }
    _agregar_csv(salida, fila)
    registro[huella] = {"archivo": ruta.name, "pdf": fila["pdf"]}
    _guardar_registro(salida, registro)
    if opciones.excel and actualizar_resumen:
        actualizar_excel(salida, progreso)

    avisos = []
    if meta["confianza_ocr"] < 60:
        avisos.append("confianza baja, revisar")
    if not buscable:
        avisos.append("PDF sin texto seleccionable: falta pdf.ttf en tessdata")
    aviso = f"  ⚠ {'; '.join(avisos)}" if avisos else ""
    progreso(f"  → {fila['pdf']} ({datos.tipo_documento}, RUT {datos.rut or '—'}){aviso}")
    return fila


def procesar(entrada: Path, salida: Path, opciones: Opciones, progreso: Progreso = print) -> list[dict]:
    archivos = cargar.listar_documentos(entrada)
    if not archivos:
        progreso(f"No se encontraron documentos soportados en {entrada}")
        return []
    filas = []
    for n, ruta in enumerate(archivos, 1):
        if salida.resolve() in ruta.resolve().parents:
            continue  # no reprocesar la carpeta de salida
        progreso(f"[{n}/{len(archivos)}]")
        try:
            fila = procesar_archivo(ruta, salida, opciones, progreso, actualizar_resumen=False)
            if fila:
                filas.append(fila)
        except Exception as e:  # un archivo malo no detiene el lote
            progreso(f"  ✗ Error con {ruta.name}: {e}")
    if opciones.excel and filas:
        actualizar_excel(salida, progreso)
    return filas


def vigilar(
    carpeta: Path, salida: Path, opciones: Opciones, intervalo: float = 3.0, progreso: Progreso = print
) -> None:
    """Procesa automáticamente lo que llegue a una carpeta (p. ej. la carpeta del escáner)."""
    progreso(f"Vigilando {carpeta} (Ctrl+C para detener)…")
    tamanos: dict[Path, int] = {}
    try:
        while True:
            for ruta in cargar.listar_documentos(carpeta):
                if salida.resolve() in ruta.resolve().parents:
                    continue
                tam = ruta.stat().st_size
                # Espera a que el archivo termine de copiarse.
                if tamanos.get(ruta) != tam:
                    tamanos[ruta] = tam
                    continue
                try:
                    procesar_archivo(ruta, salida, opciones, progreso)
                except Exception as e:
                    progreso(f"  ✗ Error con {ruta.name}: {e}")
            time.sleep(intervalo)
    except KeyboardInterrupt:
        progreso("Detenido.")
