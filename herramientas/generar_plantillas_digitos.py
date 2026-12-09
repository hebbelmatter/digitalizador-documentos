"""Genera digitalizador/datos/digitos.npz: modelos de los dígitos 0-9 y K impresos
(fuentes tipo Arial/Helvetica), usados para leer las casillas de RUT, fechas y edad.

Uso: python herramientas/generar_plantillas_digitos.py
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FUENTES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
CARACTERES = "0123456789K"
LADO = 28


def normalizar(binaria: np.ndarray) -> np.ndarray:
    """Recorta el carácter, lo escala a 28 px de alto manteniendo proporción y lo centra."""
    ys, xs = np.nonzero(binaria)
    g = binaria[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    escala = LADO / g.shape[0]
    ancho = max(1, min(LADO, int(round(g.shape[1] * escala))))
    g = cv2.resize(g, (ancho, LADO), interpolation=cv2.INTER_AREA)
    lienzo = np.zeros((LADO, LADO), np.float32)
    x0 = (LADO - ancho) // 2
    lienzo[:, x0:x0 + ancho] = g
    return lienzo / max(lienzo.max(), 1e-6)


def main() -> None:
    modelos, etiquetas = [], []
    for fuente in FUENTES:
        for tam in (24, 32, 44):
            f = ImageFont.truetype(fuente, tam)
            for c in CARACTERES:
                img = Image.new("L", (tam * 2, tam * 2), 0)
                ImageDraw.Draw(img).text((tam // 2, tam // 4), c, font=f, fill=255)
                a = np.array(img)
                for variante in (a, cv2.dilate(a, np.ones((2, 2), np.uint8)), cv2.GaussianBlur(a, (3, 3), 0)):
                    b = (variante > 100).astype(np.uint8)
                    modelos.append(normalizar(b))
                    etiquetas.append(c)
    destino = Path(__file__).resolve().parents[1] / "digitalizador" / "datos" / "digitos.npz"
    np.savez_compressed(destino, modelos=np.stack(modelos), etiquetas=np.array(etiquetas))
    print(f"{len(modelos)} modelos guardados en {destino}")


if __name__ == "__main__":
    main()
