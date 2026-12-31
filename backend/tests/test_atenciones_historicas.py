from datetime import date, datetime, timezone

import pytest

from app.core.config import settings
from app.models.sql.atencion_historica import AtencionHistorica
from app.models.sql.fiscal_period import FiscalPeriod
from app.services import atenciones_historicas as servicio


@pytest.fixture
def archivo(monkeypatch, db_session, test_company):
    monkeypatch.setattr(settings, "EVOCOMPUTO_ARCHIVO_URL", "postgresql://localhost/evocomputo_2026")
    monkeypatch.setattr(servicio, "hoy_bogota", lambda: date(2027, 1, 10))
    inicio = datetime(2027, 1, 1, 5, tzinfo=timezone.utc)
    fin = datetime(2028, 1, 1, 4, 59, 59, tzinfo=timezone.utc)
    periodo = FiscalPeriod(company_id=test_company.id, start_date=inicio, end_date=fin, is_closed=False)
    db_session.add(periodo)
    db_session.commit()
    orden = {
        "id": 41, "numero": "REP-0041", "cliente": "Cliente de prueba",
        "recepcion": datetime(2026, 12, 15, tzinfo=timezone.utc),
        "estado": "RECEIVED", "entrega_real": None, "garantia_aplicada": False,
    }
    equipos = [
        {"id": 2, "descripcion": "Computador", "serie": "S02"},
        {"id": 9, "descripcion": "Pantalla", "serie": "S09"},
    ]
    consultas = []

    def consulta(sentencia, valores=()):
        consultas.append(sentencia)
        assert sentencia.strip().startswith("SELECT")
        if "empresa_archivada" in sentencia:
            return [{"ok": 1}] if valores == (test_company.nit, test_company.dv) else []
        if "FROM ordenes o" in sentencia:
            return [{**orden, "equipos": [2, 9], "series": "S02, S09"}]
        if "FROM ordenes WHERE" in sentencia:
            return [orden.copy()] if valores == (41,) else []
        if "FROM equipos WHERE orden_id" in sentencia:
            return [e.copy() for e in equipos]
        if "FROM garantias" in sentencia:
            return []
        raise AssertionError("Consulta de archivo no esperada")

    monkeypatch.setattr(servicio, "consulta_archivo", consulta)
    return periodo, orden, consultas


def test_atenciones_preservan_orden_y_custodia_por_equipo(client, auth_headers, test_company, archivo):
    _, orden, consultas = archivo
    parametros = {"company_id": test_company.id}
    base = "/api/v1/taller-historico/ordenes"
    ruta = f"{base}/41/atenciones"

    def registrar(tipo, equipo=2, **extra):
        return client.post(ruta, headers=auth_headers, params=parametros, json={
            "tipo": tipo, "equipo_original_id": equipo, "fecha": "2027-01-03",
            "detalle": "Constancia de prueba", **extra,
        })

    assert registrar("entrega", equipo=11).status_code == 422
    assert registrar("garantia").status_code == 422
    entrega = registrar("entrega")
    assert entrega.status_code == 201 and entrega.json()["numero_original"] == "REP-0041"
    assert entrega.json()["serie_original"] == "S02"
    assert registrar("entrega").status_code == 409
    assert registrar("garantia", garantia_hasta="2027-03-01").status_code == 201
    assert registrar("reclamacion").status_code == 201
    caso = client.get(f"{base}/41", headers=auth_headers, params=parametros).json()
    assert caso["pendientes"] == [9]
    assert {e["tipo"] for e in caso["atenciones"]} == {"entrega", "garantia", "reclamacion"}
    assert caso["orden"]["estado"] == orden["estado"] == "RECEIVED"
    assert registrar("entrega", equipo=9).status_code == 201
    lista = client.get(base, headers=auth_headers, params={**parametros, "pendientes": True})
    assert lista.json() == {"ordenes": [], "total": 0}
    assert len(consultas) > 0 and all(q.strip().startswith("SELECT") for q in consultas)


def test_atenciones_rechazan_periodo_y_otra_empresa(
    client, auth_headers, db_session, test_company, test_company_b, archivo,
):
    periodo, _, _ = archivo
    parametros = {"company_id": test_company.id}
    base = "/api/v1/taller-historico/ordenes"
    ruta = f"{base}/41/atenciones"
    campos = {"tipo": "entrega", "equipo_original_id": 2, "detalle": "Constancia"}
    for fecha in ("2026-12-31", "2027-01-11"):
        respuesta = client.post(ruta, headers=auth_headers, params=parametros,
                                json={**campos, "fecha": fecha})
        assert respuesta.status_code == 422
    assert client.get(f"{base}/42", headers=auth_headers, params=parametros).status_code == 404
    assert client.get(base, headers=auth_headers, params={"company_id": test_company_b.id}).status_code == 403

    # Simula la carga de un período ya cerrado sin activar el flujo de cierre.
    db_session.query(FiscalPeriod).filter_by(id=periodo.id).update({"is_closed": True})
    db_session.commit()
    respuesta = client.post(ruta, headers=auth_headers, params=parametros,
                            json={**campos, "fecha": "2027-01-03"})
    assert respuesta.status_code == 422 and "período" in respuesta.json()["detail"]
    assert db_session.query(AtencionHistorica).count() == 0


def test_archivo_no_configurado(client, auth_headers, test_company, monkeypatch):
    monkeypatch.setattr(settings, "EVOCOMPUTO_ARCHIVO_URL", "")
    ruta = "/api/v1/taller-historico"
    params = {"company_id": test_company.id}
    assert client.get(f"{ruta}/disponibilidad", headers=auth_headers, params=params).json() == {"disponible": False}
    assert client.get(f"{ruta}/ordenes", headers=auth_headers, params=params).status_code == 404
