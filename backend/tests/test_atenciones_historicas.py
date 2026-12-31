from datetime import date, datetime, timezone

import pytest

from app.models.sql.atencion_historica import AtencionHistorica
from app.models.sql.fiscal_period import FiscalPeriod
from app.models.sql.company import Company
from app.models.sql.repair import RepairOrder, RepairItem
from app.services.archivo_empresa import archivar_empresa
from app.services import atenciones_historicas as servicio


@pytest.fixture
def archivo(monkeypatch, db_session, test_company):
    monkeypatch.setattr(servicio, "hoy_bogota", lambda: date(2027, 1, 10))
    inicio = datetime(2027, 1, 1, 5, tzinfo=timezone.utc)
    fin = datetime(2028, 1, 1, 4, 59, 59, tzinfo=timezone.utc)
    periodo = FiscalPeriod(company_id=test_company.id, start_date=inicio, end_date=fin, is_closed=False)
    anterior = Company(name="Evocomputo", nit="900222333", dv="7", legal_representative="Prueba",
                       fecha_inicio_actividades=date(2024, 1, 1), is_active=True)
    db_session.add_all([periodo, anterior])
    db_session.flush()
    orden = RepairOrder(id=41, company_id=anterior.id, order_number="REP-0041", status="RECEIVED",
                        issue_date=datetime(2026, 12, 15, tzinfo=timezone.utc))
    db_session.add(orden)
    db_session.flush()
    db_session.add_all([
        RepairItem(id=2, repair_order_id=41, description="Computador", serial_number="S02"),
        RepairItem(id=9, repair_order_id=41, description="Pantalla", serial_number="S09"),
    ])
    db_session.commit()
    archivar_empresa(db_session, anterior.id, anterior.nit, 2026, "Operador", "Corte de prueba")
    test_company.nit, test_company.dv = "900222333", "7"
    db_session.commit()
    return periodo, orden


def test_atenciones_preservan_orden_y_custodia_por_equipo(client, auth_headers, test_company, archivo):
    _, orden = archivo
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
    assert caso["orden"]["estado"] == orden.status == "RECEIVED"
    assert orden.actual_delivery_date is None
    assert registrar("entrega", equipo=9).status_code == 201
    lista = client.get(base, headers=auth_headers, params={**parametros, "pendientes": True})
    assert lista.json() == {"ordenes": [], "total": 0}


def test_atenciones_rechazan_periodo_y_otra_empresa(
    client, auth_headers, db_session, test_company, test_company_b, archivo,
):
    periodo, _ = archivo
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


def test_empresa_sin_archivo(client, auth_headers, test_company):
    ruta = "/api/v1/taller-historico"
    params = {"company_id": test_company.id}
    assert client.get(f"{ruta}/disponibilidad", headers=auth_headers, params=params).json() == {"disponible": False}
    assert client.get(f"{ruta}/ordenes", headers=auth_headers, params=params).status_code == 404
