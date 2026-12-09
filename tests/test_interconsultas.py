import io
from datetime import date

import openpyxl

from digitalizador.interconsulta import normalizar_destino, reconocer_priorizador
from digitalizador.planilla_sic import agregar_a_planilla, mes_actual


def test_reconocer_priorizador():
    assert reconocer_priorizador("Derivar a VAPO") == "UAPO"
    assert reconocer_priorizador("Atencion x JVNAEB") == "JUNAEB"
    assert reconocer_priorizador("corresponde UOM") == "UOM"
    assert reconocer_priorizador("garabato ilegible") == ""


def test_normalizar_destino():
    assert normalizar_destino("Centro de Salud Familiar Padre Damián Molokai") == "CESFAM PADRE DAMIAN MOLOKAI"
    assert normalizar_destino("Consultorio Marcelo Mena") == "CONSULTORIO MARCELO MENA"


def test_mes_actual():
    assert mes_actual(date(2026, 12, 9)) == "DICIEMBRE"


def _sic(**kw):
    base = dict(archivo="x.pdf", folio="Ws100001", fecha_sic="2025-02-04", rut="12.345.678-5",
                nombre="ANA PEREZ SOTO", servicio="OFTALMOLOGIA", destino="CESFAM PLACERES",
                edad=10, priorizador="JUNAEB")
    base.update(kw)
    return base


def test_planilla_hojas_y_duplicados():
    sics = [_sic(), _sic(folio="Ws100002", priorizador="UOM", edad=70), _sic(folio="Ws100003", priorizador="", edad=80)]
    datos, res = agregar_a_planilla(None, sics, mes="ENERO")
    assert res.por_hoja == {"Hoja1": 1, ">65": 2}
    wb = openpyxl.load_workbook(io.BytesIO(datos))
    fila = [wb["Hoja1"].cell(15, c).value for c in range(1, 10)]
    assert fila[0] == "ENERO" and fila[2] == "Ws100001" and fila[3] == "12345678-5"
    assert fila[6] == "CORRESPONDE ATENCION JUNAEB" and fila[8] == "OCR"
    assert wb["Hoja1"].cell(15, 2).number_format == "dd/mm/yyyy"
    assert wb[">65"].cell(15, 7).value == "CORRESPONDE ATENCION UOM"
    assert not wb[">65"].cell(16, 7).value  # sin indicación: queda vacía para completar
    # Volver a agregar los mismos folios no los duplica
    _, res2 = agregar_a_planilla(datos, sics)
    assert len(res2.agregadas) == 0 and len(res2.duplicadas) == 3
