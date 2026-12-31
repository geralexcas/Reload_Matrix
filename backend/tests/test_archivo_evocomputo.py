from fastapi.testclient import TestClient

from scripts import archivo_evocomputo as archivo


def test_archivo_pendientes_es_de_consulta(monkeypatch):
    monkeypatch.setenv("EVOCOMPUTO_ARCHIVO_CLAVE", "clave-local-prueba")
    llamadas = []

    def consultar(sentencia, parametros):
        llamadas.append((sentencia, parametros))
        return [{
            "id": 9, "numero": "REP-0009", "fecha": "2026-05-01",
            "cliente": "Cliente <Prueba>", "series": "SER-9", "estado": "RECEIVED", "garantias": 0,
        }]

    monkeypatch.setattr(archivo, "consultar", consultar)
    with TestClient(archivo.app) as cliente:
        assert cliente.get("/pendientes").status_code == 401
        assert cliente.get("/pendientes", auth=("consulta", "incorrecta")).status_code == 401
        respuesta = cliente.get(
            "/pendientes", params={"buscar": "SER_9%", "pagina": 2},
            auth=("consulta", "clave-local-prueba"),
        )
        assert respuesta.status_code == 200
        assert "REP-0009" in respuesta.text and "Cliente &lt;Prueba&gt;" in respuesta.text
        assert cliente.post("/ordenes/9", auth=("consulta", "clave-local-prueba")).status_code == 405
    consulta, parametros = llamadas[0]
    assert "FROM pendientes" in consulta and "SELECT" in consulta
    assert parametros == {"patron": "%SER!_9!%%", "limite": 26, "desplazamiento": 25}


def test_detalle_muestra_equipo_original_y_reclamacion(monkeypatch):
    monkeypatch.setenv("EVOCOMPUTO_ARCHIVO_CLAVE", "clave-local-prueba")

    def consultar(sentencia, parametros):
        assert parametros == (9,)
        if "FROM ordenes" in sentencia:
            return [{
                "numero": "REP-9", "cliente": "Cliente", "recepcion": "2026-01-02",
                "estado": "DELIVERED", "entrega_estimada": None, "entrega_real": "2026-03-01",
                "problema": "Falla", "diagnostico": "Pieza", "notas": None, "garantia_aplicada": True,
            }]
        if "FROM equipos" in sentencia:
            return [{
                "descripcion": "Equipo original", "marca": None, "modelo": None,
                "serie": "SER-9", "falla": "Prueba", "garantia_estado": "IN_WARRANTY",
            }]
        return [{
            "tipo": "SERVICE", "estado": "CLAIMED", "inicio": "2026-03-01", "fin": "2026-09-01",
            "descripcion": "Servicio", "condiciones": "Condiciones", "reclamacion_fecha": "2026-04-01",
            "reclamacion": "Reclamo original", "resolucion": None,
        }]

    monkeypatch.setattr(archivo, "consultar", consultar)
    with TestClient(archivo.app) as cliente:
        respuesta = cliente.get("/ordenes/9", auth=("consulta", "clave-local-prueba"))
    assert respuesta.status_code == 200
    assert all(texto in respuesta.text for texto in ("REP-9", "SER-9", "Reclamo original"))
