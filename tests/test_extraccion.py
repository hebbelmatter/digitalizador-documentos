from digitalizador import extraccion as ex


def test_digito_verificador():
    assert ex.digito_verificador(11111111) == "1"
    assert ex.digito_verificador(12345678) == "5"
    assert ex.rut_valido("12.345.678-5")
    assert not ex.rut_valido("12.345.678-9")


def test_buscar_ruts_filtra_invalidos():
    texto = "RUN: 12.345.678-5  otro 12345678-9  apoderado 11.111.111-1"
    assert ex.buscar_ruts(texto) == ["12.345.678-5", "11.111.111-1"]


def test_fechas():
    texto = "Santiago, 3 de marzo de 2025. Nacimiento: 14/07/2012"
    assert ex.buscar_fechas(texto) == ["2025-03-03", "2012-07-14"]


def test_nombre():
    assert ex.buscar_nombre("Nombre del alumno: MARÍA JOSÉ PÉREZ SOTO\nRUT 1-9") == "María José Pérez Soto"
    assert ex.buscar_nombre("Nombres: Juan Pablo González Rojas RUT 12.345.678-5") == "Juan Pablo González Rojas"
    # Valor en la línea siguiente y etiqueta previa sin valor
    texto = "Se certifica que el(la) alumno(a):\n\nNombre del alumno:\n\nMARÍA JOSÉ PÉREZ SOTO\n\nRUN: 1-9"
    assert ex.buscar_nombre(texto) == "María José Pérez Soto"
    assert ex.buscar_nombre("Certifico que don Juan Pablo González Rojas, RUT 1-9") == "Juan Pablo González Rojas"
    assert ex.buscar_nombre("Nombre: MARÍA DE LOS ÁNGELES ROJAS") == "María de los Ángeles Rojas"
    assert ex.buscar_nombre("Firma del postulante") == ""


def test_correo_telefono():
    t = "Correo: Ana.Diaz@Gmail.com  Fono +56 9 8765 4321"
    assert ex.buscar_correos(t) == ["ana.diaz@gmail.com"]
    assert ex.buscar_telefonos(t) == ["+56987654321"]


def test_clasificar():
    assert ex.clasificar("SOLICITUD DE INTERCONSULTA especialidad de destino") == "interconsulta"
    assert ex.clasificar("Epicrisis - fecha de egreso") == "epicrisis"
    assert ex.clasificar("RUN 12.345.678-5") == "otro"  # "RUN" solo ya no es cédula
    assert ex.clasificar("hola") == "otro"


def test_fechas_imposibles_se_descartan():
    assert ex.buscar_fechas("control 21/07/2073 y 31/02/2023 y 05/03/2023") == ["2023-03-05"]


def test_nombre_paciente():
    assert ex.buscar_nombre("Paciente: EVELYN DANIELA MARABOLI ROJAS  Edad: 34") == "Evelyn Daniela Maraboli Rojas"


def test_documento_rut_mas_frecuente():
    paginas = [
        "EPICRISIS\nPaciente: ANA ROJAS DIAZ\nRUT: 12.345.678-5\nMédico: 11.111.111-1",
        "Evolución\nPaciente: ANA ROJAS DIAZ RUT 12.345.678-5 control 03/05/2023",
        "Resultado de laboratorio hemograma RUT 12.345.678-5 fecha 10/01/2022",
    ]
    d = ex.extraer_documento(paginas, [90, 85, 70])
    assert d.rut == "12.345.678-5"
    assert d.otros_ruts == ["11.111.111-1"]
    assert d.nombre == "Ana Rojas Diaz"
    assert (d.fecha_min, d.fecha_max) == ("2022-01-10", "2023-05-03")
    assert [p.tipo for p in d.paginas] == ["epicrisis", "evolucion_clinica", "resultado_examen"]
    assert "cedula_identidad" not in d.tipos_encontrados
