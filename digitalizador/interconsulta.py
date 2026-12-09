"""Lectura de Solicitudes de Interconsulta (SIC) del Servicio de Salud Valparaíso-San Antonio.

De cada PDF escaneado obtiene: folio SIDRA, fecha de solicitud, RUT, nombre del paciente,
unidad o especialidad, establecimiento de origen, edad y la indicación manuscrita del
priorizador (UOM, JUNAEB, UAPO…), que se escribe a mano junto al timbre "NO PERTINENTE".

La letra manuscrita no se puede leer de forma confiable con OCR local, así que además de
intentar leerla se guarda un recorte de esa zona para confirmarla en pantalla.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from PIL import Image

from . import cargar, extraccion, limpieza, ocr

# Indicaciones posibles del priorizador. Agrega aquí otras si aparecen.
PRIORIZADORES = ["UOM", "JUNAEB", "UAPO"]
# Variantes que el OCR suele producir para cada una.
_VARIANTES = {
    "UOM": ["UOM", "VOM", "U0M", "UON", "OUM"],
    "JUNAEB": ["JUNAEB", "JVNAEB", "JUNAED", "JUNAE", "UNAEB", "JUAEB", "NAEB"],
    "UAPO": ["UAPO", "VAPO", "UAP0", "VAP0", "UAPD", "UAP"],
}
EDAD_ADULTO_MAYOR = 65

# Abreviaturas para la columna DESTINO (edítalas según la costumbre del servicio).
ABREVIATURAS_DESTINO = {
    "CENTRO DE SALUD FAMILIAR": "CESFAM",
}


@dataclass
class Palabra:
    texto: str
    x: int
    y: int
    w: int
    h: int

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2


@dataclass
class DatosSIC:
    archivo: str = ""
    folio: str = ""
    fecha_sic: str = ""  # AAAA-MM-DD
    rut: str = ""
    nombre: str = ""
    servicio: str = ""
    destino: str = ""
    edad: int | None = None
    priorizador: str = ""
    priorizador_origen: str = ""  # "manuscrito", "edad" o "" (sin sugerencia)
    texto_manuscrito: str = ""
    avisos: list[str] = field(default_factory=list)
    recorte_png: bytes = b""  # zona manuscrita, para revisión

    def como_dict(self) -> dict:
        d = asdict(self)
        d.pop("recorte_png")
        return d


# ------------------------------------------------------------ utilidades ---


def _sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def normalizar_mayus(s: str) -> str:
    return re.sub(r"\s+", " ", _sin_tildes(s).upper()).strip(" .:-")


def normalizar_destino(s: str) -> str:
    s = normalizar_mayus(s)
    for largo, corto in ABREVIATURAS_DESTINO.items():
        s = re.sub(rf"^{largo}\b", corto, s)
    return s


def _sin_lineas(gris: np.ndarray) -> np.ndarray:
    """Borra las líneas y casillas del formulario para que los números se lean bien."""
    bw = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    largo = max(30, gris.shape[1] // 55)
    h = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (largo, 1)))
    v = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, largo)))
    lineas = cv2.dilate(h | v, np.ones((3, 3), np.uint8))
    return 255 - cv2.bitwise_and(bw, cv2.bitwise_not(lineas))


def _palabras(img: np.ndarray, idioma: str) -> list[Palabra]:
    d = pytesseract.image_to_data(
        Image.fromarray(img), lang=idioma, config="--psm 11", output_type=pytesseract.Output.DICT
    )
    return [
        Palabra(t.strip(), d["left"][i], d["top"][i], d["width"][i], d["height"][i])
        for i, t in enumerate(d["text"])
        if t.strip()
    ]


def _buscar(palabras: list[Palabra], patron: str, despues_y: int = -1) -> list[Palabra]:
    r = re.compile(patron, re.IGNORECASE)
    return sorted((p for p in palabras if r.fullmatch(_sin_tildes(p.texto)) and p.y > despues_y), key=lambda p: (p.y, p.x))


def _misma_linea(palabras: list[Palabra], ref: Palabra, tolerancia: float = 0.7) -> list[Palabra]:
    return sorted((p for p in palabras if abs((p.y + p.h / 2) - (ref.y + ref.h / 2)) < ref.h * tolerancia), key=lambda p: p.x)


def _leer_banda(img: np.ndarray, x0: int, y0: int, x1: int, y1: int, permitidos: str) -> str:
    alto, ancho = img.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(ancho, x1), min(alto, y1)
    if x1 <= x0 or y1 <= y0:
        return ""
    recorte = cv2.copyMakeBorder(img[y0:y1, x0:x1], 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    return pytesseract.image_to_string(
        Image.fromarray(recorte), config=f"--psm 7 -c tessedit_char_whitelist={permitidos}"
    ).strip()


# ------------------------------------------------------- campos impresos ---


def _folio(palabras: list[Palabra], texto: str) -> str:
    for p in palabras:
        m = re.fullmatch(r"W\s?[sS5$]?(\d{5,7})", p.texto)
        if m:
            return f"Ws{m.group(1)}"
    m = re.search(r"SIDRA\W*W\s?[sS5$]?\s?(\d{5,7})", texto)
    return f"Ws{m.group(1)}" if m else ""


def _fecha_sic(img: np.ndarray, palabras: list[Palabra]) -> str:
    sol = [p for p in _buscar(palabras, r"SOLICITUD") if any(q.texto.upper() == "FECHA" for q in _misma_linea(palabras, p))]
    if not sol:
        return ""
    etiquetas = [p for p in palabras if p.y >= sol[0].y - sol[0].h and p.y <= sol[0].y2 + sol[0].h]
    dia = next((p for p in etiquetas if _sin_tildes(p.texto).lower().startswith("dia")), None)
    anio = next((p for p in etiquetas if _sin_tildes(p.texto).lower().startswith("ano")), None)
    if not dia or not anio:
        return ""
    y0, y1 = dia.y2 + 2, dia.y2 + int(dia.h * 3.5)
    # 1) números que el OCR ya encontró bajo las etiquetas
    nums = sorted((p for p in palabras if y0 <= p.y <= y1 and dia.x - 2 * dia.w <= p.x <= anio.x2 + 2 * anio.w
                   and p.texto.isdigit()), key=lambda p: p.x)
    candidatos = [" ".join(p.texto for p in nums)]
    # 2) lectura de la banda sin casillas
    candidatos.append(_leer_banda(img, dia.x - 2 * dia.w, y0, anio.x2 + 2 * anio.w, y1, "0123456789 "))
    for c in candidatos:
        m = re.search(r"(\d{1,2})\D+(\d{1,2})\D+(\d{4})", c)
        if m:
            d, mes, a = (int(g) for g in m.groups())
            try:
                return date(a, mes, d).isoformat()
            except ValueError:
                continue
    return ""


def _leer_casillas(gris: np.ndarray, x0: int, y0: int, x1: int, y1: int, permitidos: str) -> list[str]:
    """Lee un dígito por casilla: encuentra las líneas verticales de las casillas y lee cada una aparte."""
    alto, ancho = gris.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(ancho, x1), min(alto, y1)
    banda = gris[y0:y1, x0:x1]
    if banda.size == 0:
        return []
    bw = cv2.threshold(banda, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    vert = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(10, int(banda.shape[0] * 0.6)))))
    cols = np.nonzero(vert.sum(axis=0) > 0)[0]
    if len(cols) < 2:
        return []
    lineas, grupo = [], [cols[0]]
    for c in cols[1:]:
        if c - grupo[-1] > 3:
            lineas.append(int(np.mean(grupo)))
            grupo = []
        grupo.append(c)
    lineas.append(int(np.mean(grupo)))
    salida = []
    for a, b in zip(lineas, lineas[1:]):
        if b - a < banda.shape[0] * 0.4 or b - a > banda.shape[0] * 2.5:
            continue  # no es una casilla
        salida.append(_leer_celda(bw[:, a + 4:b - 3], permitidos))
    # Quita casillas vacías al inicio/fin; las del medio quedan como "?" (ilegibles)
    while salida and salida[0] == "":
        salida.pop(0)
    while salida and salida[-1] == "":
        salida.pop()
    return [c or "?" for c in salida if c != "-"]


_LADO = 28
_MODELOS: tuple[np.ndarray, np.ndarray] | None = None


def _modelos_digitos() -> tuple[np.ndarray, np.ndarray]:
    global _MODELOS
    if _MODELOS is None:
        datos = np.load(Path(__file__).parent / "datos" / "digitos.npz")
        modelos = datos["modelos"].reshape(len(datos["modelos"]), -1)
        modelos = modelos - modelos.mean(axis=1, keepdims=True)
        modelos /= np.linalg.norm(modelos, axis=1, keepdims=True) + 1e-6
        _MODELOS = (modelos, datos["etiquetas"])
    return _MODELOS


def _normalizar_glifo(binaria: np.ndarray) -> np.ndarray:
    ys, xs = np.nonzero(binaria)
    g = binaria[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    escala = _LADO / g.shape[0]
    ancho = max(1, min(_LADO, int(round(g.shape[1] * escala))))
    g = cv2.resize(g, (ancho, _LADO), interpolation=cv2.INTER_AREA)
    lienzo = np.zeros((_LADO, _LADO), np.float32)
    x0 = (_LADO - ancho) // 2
    lienzo[:, x0:x0 + ancho] = g
    return lienzo / max(lienzo.max(), 1e-6)


def _comparar_digito(binaria: np.ndarray, permitidos: str) -> tuple[str, float]:
    """Compara el carácter con los modelos de dígitos impresos. Devuelve (carácter, similitud 0-1)."""
    modelos, etiquetas = _modelos_digitos()
    v = _normalizar_glifo(binaria).reshape(-1)
    v = v - v.mean()
    v /= np.linalg.norm(v) + 1e-6
    sim = modelos @ v
    mejor = {}
    for e, sc in zip(etiquetas, sim):
        if e in permitidos and sc > mejor.get(e, -1):
            mejor[e] = float(sc)
    if not mejor:
        return "", 0.0
    c = max(mejor, key=mejor.get)
    return str(c), mejor[c]


def _leer_celda(celda: np.ndarray, permitidos: str) -> str:
    """Devuelve el carácter de una casilla, "" si está vacía o "-" si es el guion del RUT."""
    alto, ancho = celda.shape[:2]
    n, etiquetas, st, _ = cv2.connectedComponentsWithStats(celda)
    # Trozos del carácter: se descartan restos de los bordes de la casilla y manchas mínimas.
    # (En escaneos tenues un dígito puede venir partido en varios trozos.)
    partes = []
    for i in range(1, n):
        x, y, w, h, area = st[i]
        delgado = h < alto * 0.2
        es_borde = (delgado and (w > ancho * 0.6 or y < alto * 0.2 or y + h > alto * 0.8)) or y <= 1 or y + h >= alto - 1
        if area >= 4 and not es_borde:
            partes.append(i)
    if not partes:
        return ""
    mascara = (np.isin(etiquetas, partes)).astype(np.uint8)
    ys, xs = np.nonzero(mascara)
    alto_glifo, ancho_glifo = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    if alto_glifo < alto * 0.25:
        es_guion = ancho_glifo > alto_glifo * 1.5 and alto * 0.3 < ys.mean() < alto * 0.7
        return "-" if es_guion else ""
    if mascara.sum() < 25:
        return ""
    c, similitud = _comparar_digito(mascara, permitidos)
    if similitud >= 0.55:
        return c
    # Segunda opinión: Tesseract sobre el carácter aislado
    ys, xs = np.nonzero(mascara)
    digito = (mascara[ys.min():ys.max() + 1, xs.min():xs.max() + 1] * 255).astype(np.uint8)
    img = cv2.copyMakeBorder(255 - digito, 12, 12, 20, 20, cv2.BORDER_CONSTANT, value=255)
    img = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    t = pytesseract.image_to_string(Image.fromarray(img), config=f"--psm 10 -c tessedit_char_whitelist={permitidos}").strip()
    return t[0] if t else "?"


def _rut(img: np.ndarray, gris: np.ndarray, palabras: list[Palabra]) -> tuple[str, bool]:
    etiquetas = _buscar(palabras, r"RUN:?")
    for run in etiquetas[:2]:
        # El campo termina donde empieza "5. Si es recién nacido…"
        linea = _misma_linea(palabras, run)
        fin = next((p for p in linea if p.x > run.x2 + run.h * 10 and re.fullmatch(r"5\.", p.texto)), None)
        si = next((p for p in linea if p.x > run.x2 + run.h * 10 and re.fullmatch(r"Si", p.texto, re.I)), None)
        if fin:
            x1 = fin.x - 5
        elif si:
            x1 = si.x - int(si.h * 2)
        else:
            x1 = run.x2 + run.h * 40
        y0, y1 = run.y - int(run.h * 0.9), run.y2 + int(run.h * 0.9)
        lecturas = [
            "".join(_leer_casillas(gris, run.x2 + 5, y0, x1, y1, "0123456789K")),
            _leer_banda(img, run.x2 + 5, y0, x1, y1, "0123456789Kk-"),
            _leer_banda(gris, run.x2 + 5, y0, x1, y1, "0123456789Kk-"),
        ]
        for lectura in lecturas:
            limpio = re.sub(r"[^\dKk]", "", lectura).upper()
            if len(limpio) >= 8:
                rut = f"{limpio[:-1]}-{limpio[-1]}"
                if extraccion.rut_valido(rut):
                    return rut, True
        # Una sola casilla ilegible en el cuerpo: el dígito verificador permite deducirla.
        casillas = lecturas[0]
        if 8 <= len(casillas) <= 9 and casillas[:-1].count("?") == 1 and casillas[-1] != "?":
            for d in "0123456789":
                prueba = casillas[:-1].replace("?", d)
                if extraccion.digito_verificador(int(prueba)) == casillas[-1]:
                    return f"{prueba}-{casillas[-1]}", False  # deducido: se pide revisar
    # Alternativa: cualquier RUT válido escrito en el texto
    texto = " ".join(p.texto for p in palabras)
    ruts = extraccion.buscar_ruts(texto)
    if ruts:
        return ruts[0].replace(".", ""), True
    return "", False


def _edad(img: np.ndarray, palabras: list[Palabra]) -> int | None:
    for et in _buscar(palabras, r"Edad:?"):
        linea = _misma_linea(palabras, et)
        anios = next((p for p in linea if p.x > et.x and _sin_tildes(p.texto).lower().startswith("ano")), None)
        if not anios:
            continue
        dias = next((p for p in linea if p.x > anios.x2 and _sin_tildes(p.texto).lower().startswith("dia")), None)
        x1 = dias.x - 5 if dias else anios.x2 + anios.w * 3
        num = next((p for p in linea if anios.x2 < p.x < x1 and p.texto.isdigit()), None)
        valor = num.texto if num else _leer_banda(img, anios.x2 + 5, anios.y - int(anios.h * 0.6), x1, anios.y2 + int(anios.h * 0.6), "0123456789")
        if valor.isdigit() and 0 <= int(valor) <= 120:
            return int(valor)
    return None


def _nombre(palabras: list[Palabra]) -> str:
    etiqueta = next(iter(_buscar(palabras, r"Nombres")), None)
    if not etiqueta:
        return ""
    linea_et = _misma_linea(palabras, etiqueta)
    primera = linea_et[0]
    # Columnas: Apellido paterno | Apellido materno | Nombres
    corte_materno = next((p.x for p in linea_et if p.x > primera.x + (etiqueta.x - primera.x) * 0.35), etiqueta.x)
    corte_nombres = etiqueta.x - etiqueta.h
    candidatos = [p for p in palabras if etiqueta.y - etiqueta.h * 3.2 <= p.y <= etiqueta.y - etiqueta.h * 0.4
                  and p.x >= primera.x - etiqueta.h * 3 and re.search(r"[A-Za-zÁÉÍÓÚÑ]", p.texto)
                  and not re.search(r"nombre", p.texto, re.I)]
    paterno = [p.texto for p in sorted(candidatos, key=lambda p: p.x) if p.cx < corte_materno]
    materno = [p.texto for p in sorted(candidatos, key=lambda p: p.x) if corte_materno <= p.cx < corte_nombres]
    nombres = [p.texto for p in sorted(candidatos, key=lambda p: p.x) if p.cx >= corte_nombres]
    return normalizar_mayus(" ".join(nombres + paterno + materno))


def _texto_tras_etiqueta(palabras: list[Palabra], patron: str, hasta: str | None = None) -> str:
    for et in _buscar(palabras, patron):
        linea = [p for p in _misma_linea(palabras, et) if p.x > et.x2]
        salida = []
        for p in linea:
            if hasta and re.fullmatch(hasta, _sin_tildes(p.texto), re.I):
                break
            salida.append(p.texto)
        if salida:
            return " ".join(salida)
    return ""


# ---------------------------------------------- indicación manuscrita ---


def _mascaras_color(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hh, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    rojo = (((hh < 12) | (hh > 155)) & (s > 35) & (v > 90)).astype(np.uint8) * 255
    azul = ((hh >= 95) & (hh <= 135) & (s > 45) & (v < 235)).astype(np.uint8) * 255
    rojo = cv2.morphologyEx(rojo, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    azul = cv2.morphologyEx(azul, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return rojo, azul


def _caja_timbre(rojo: np.ndarray) -> tuple[int, int, int, int] | None:
    """Caja del timbre rojo "NO PERTINENTE" (la mancha roja más grande)."""
    unido = cv2.dilate(rojo, np.ones((31, 61), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(unido)
    cajas = [st[i] for i in range(1, n) if st[i][4] > 15000]
    if not cajas:
        return None
    x, y, w, h, _ = max(cajas, key=lambda c: c[4])
    return int(x), int(y), int(w), int(h)


def _zona_manuscrita(paginas: list[np.ndarray]) -> tuple[np.ndarray | None, np.ndarray | None]:
    """Devuelve (recorte en color, máscara de tinta azul) de la zona del priorizador."""
    orden = list(range(1, len(paginas))) + [0]  # normalmente en la 2ª hoja; si no, en la 1ª
    mejor = None
    for i in orden:
        rgb = paginas[i]
        rojo, azul = _mascaras_color(rgb)
        caja = _caja_timbre(rojo)
        if caja:
            x, y, w, h = caja
            alto, ancho = rgb.shape[:2]
            x0, x1 = max(0, x - w // 3), min(ancho, x + w + w // 3)
            y0, y1 = max(0, y - h), min(alto, y + h * 4)
            return rgb[y0:y1, x0:x1], azul[y0:y1, x0:x1]
        if i != 0:
            pixeles = int((azul > 0).sum())
            if pixeles > 1500 and (mejor is None or pixeles > mejor[0]):
                mejor = (pixeles, i, azul)
    if mejor:
        _, i, azul = mejor
        ys, xs = np.nonzero(azul)
        x0, y0 = max(0, xs.min() - 60), max(0, ys.min() - 60)
        x1, y1 = xs.max() + 60, ys.max() + 60
        return paginas[i][y0:y1, x0:x1], azul[y0:y1, x0:x1]
    return None, None


def _png(rgb: np.ndarray, ancho_max: int = 900) -> bytes:
    img = Image.fromarray(rgb)
    if img.width > ancho_max:
        img = img.resize((ancho_max, int(img.height * ancho_max / img.width)))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def reconocer_priorizador(texto: str) -> str:
    """Busca UOM / JUNAEB / UAPO (o variantes típicas del OCR) en un texto."""
    fichas = re.findall(r"[A-Z0-9$]{3,}", _sin_tildes(texto).upper())
    mejor, puntaje = "", 0.0
    for ficha in fichas:
        for clave, variantes in _VARIANTES.items():
            for var in variantes:
                if var in ficha and len(var) >= 4:
                    return clave
                r = SequenceMatcher(None, ficha, var).ratio()
                if r > puntaje:
                    mejor, puntaje = clave, r
    return mejor if puntaje >= 0.8 else ""


def _leer_manuscrito(recorte: np.ndarray, azul: np.ndarray, idioma: str) -> str:
    textos = []
    solo_azul = 255 - cv2.dilate(azul, np.ones((2, 2), np.uint8))
    for imagen in (solo_azul, cv2.cvtColor(recorte, cv2.COLOR_RGB2GRAY)):
        for psm in (6, 11):
            try:
                textos.append(pytesseract.image_to_string(Image.fromarray(imagen), lang=idioma, config=f"--psm {psm}"))
            except pytesseract.TesseractError:
                pass
    return " | ".join(" ".join(t.split()) for t in textos if t.strip())


# ------------------------------------------------------------- principal ---


def leer_sic(ruta: Path, idioma: str = ocr.IDIOMA_POR_DEFECTO, dpi: int = 300) -> DatosSIC:
    datos = DatosSIC(archivo=ruta.name)
    paginas = [np.array(p.convert("RGB")) for p in cargar.cargar_paginas(ruta, dpi=dpi)]
    if not paginas:
        datos.avisos.append("El archivo no tiene páginas legibles")
        return datos

    gris = cv2.cvtColor(paginas[0], cv2.COLOR_RGB2GRAY)
    gris = limpieza.enderezar(gris, gris)
    limpio = _sin_lineas(gris)
    palabras = _palabras(limpio, idioma)
    texto = " ".join(p.texto for p in palabras)
    if "INTERCONSULTA" not in _sin_tildes(texto).upper():
        datos.avisos.append("La 1ª página no parece una Solicitud de Interconsulta")

    datos.folio = _folio(palabras, texto)
    datos.fecha_sic = _fecha_sic(limpio, palabras)
    datos.rut, valido = _rut(limpio, gris, palabras)
    datos.nombre = _nombre(palabras)
    datos.servicio = normalizar_mayus(_texto_tras_etiqueta(palabras, r"Especialidad:?", hasta=r"DATOS|\d+\."))
    datos.destino = normalizar_destino(_texto_tras_etiqueta(palabras, r"Establecimiento:?", hasta=r"2\.?|Unidad"))
    datos.edad = _edad(limpio, palabras)

    recorte, azul = _zona_manuscrita(paginas)
    if recorte is not None:
        datos.recorte_png = _png(recorte)
        datos.texto_manuscrito = _leer_manuscrito(recorte, azul, idioma)
        datos.priorizador = reconocer_priorizador(datos.texto_manuscrito)
        if datos.priorizador:
            datos.priorizador_origen = "manuscrito"
    if not datos.priorizador and datos.edad is not None and datos.edad >= EDAD_ADULTO_MAYOR:
        datos.priorizador, datos.priorizador_origen = "UOM", "edad"

    for campo, etiqueta in (("folio", "folio"), ("fecha_sic", "fecha"), ("rut", "RUT"), ("nombre", "nombre"),
                            ("servicio", "servicio"), ("destino", "establecimiento")):
        if not getattr(datos, campo):
            datos.avisos.append(f"No se pudo leer el {etiqueta}")
    if datos.rut and not valido:
        datos.avisos.append("RUT: una casilla ilegible se completó con el dígito verificador, revisar")
    if not datos.priorizador:
        datos.avisos.append("Falta confirmar la indicación del priorizador")
    elif datos.priorizador_origen != "manuscrito":
        datos.avisos.append("Indicación del priorizador sugerida por la edad: confirmar")
    return datos
