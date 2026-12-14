"""El servidor local solo responde a la propia página del programa."""
from pathlib import Path

import pytest

from digitalizador.web import crear_app

BASE = "http://127.0.0.1:8765"


@pytest.fixture()
def cliente(tmp_path: Path):
    return crear_app(tmp_path).test_client()


def test_host_ajeno_rechazado(cliente):
    assert cliente.get("/interconsultas", base_url="http://malicioso.example").status_code == 403


def test_post_desde_otro_sitio_rechazado(cliente):
    r = cliente.post("/abrir-carpeta", base_url=BASE, headers={"Origin": "https://malicioso.example"})
    assert r.status_code == 403
    r = cliente.post("/sic/agregar", json={"items": []}, base_url=BASE, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_post_desde_la_propia_pagina(cliente):
    r = cliente.post("/sic/agregar", json={"items": []}, base_url=BASE, headers={"Origin": BASE})
    assert r.status_code == 200


def test_no_sale_de_la_carpeta_de_resultados(cliente):
    assert cliente.get("/archivo/../../etc/passwd", base_url=BASE).status_code == 404


def test_cabeceras_de_seguridad(cliente):
    h = cliente.get("/interconsultas", base_url=BASE).headers
    assert h["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in h["Content-Security-Policy"]
    assert h["X-Content-Type-Options"] == "nosniff"
