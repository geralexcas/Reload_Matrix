from datetime import date, datetime, timezone

import pytest

from app.core.tenant_context import current_tenant_id
from app.models.sql.company import Company
from app.models.sql.company_archive import CompanyArchive
from app.models.sql.repair import RepairItem, RepairOrder
from app.services.archivo_empresa import archivar_empresa
from app.services import atenciones_historicas as historico


def preparar_empresa(db, nombre, nit):
    empresa = Company(name=nombre, nit=nit, dv="7", legal_representative="Prueba",
                      fecha_inicio_actividades=date(2024, 1, 1), is_active=True)
    db.add(empresa)
    db.commit()
    return empresa


def test_archivo_libera_nit_y_conserva_recepciones_aisladas(db_session, monkeypatch):
    db = db_session
    anterior = preparar_empresa(db, "Evocomputo", "900222333")
    otra = preparar_empresa(db, "Otro negocio", "900444555")
    orden = RepairOrder(company_id=anterior.id, order_number="REP-ARCH", status="RECEIVED",
                        issue_date=datetime(2026, 12, 10, tzinfo=timezone.utc))
    ajena = RepairOrder(company_id=otra.id, order_number="REP-AJENA",
                        issue_date=datetime(2026, 12, 11, tzinfo=timezone.utc))
    db.add_all([orden, ajena])
    db.flush()
    db.add(RepairItem(repair_order_id=orden.id, description="Equipo", serial_number="SER1"))
    db.commit()
    oid, anterior_id, otra_id = orden.id, anterior.id, otra.id
    with pytest.raises(ValueError):
        archivar_empresa(db, anterior_id, "incorrecto", 2026, "Operador", "Corte")
    archivar_empresa(db, anterior_id, "900222333", 2026, "Operador", "Corte autorizado")
    assert anterior.nit is None and not anterior.is_active
    assert db.get(CompanyArchive, anterior_id).nit_original == "900222333"
    nueva = preparar_empresa(db, "Evocomputo 2027", "900222333")
    monkeypatch.setattr(historico.settings, "EVOCOMPUTO_ARCHIVO_URL", "")
    token = current_tenant_id.set(nueva.id)
    try:
        assert historico.validar_archivo(db, nueva)
        assert not historico.validar_archivo(db, otra)
        lista = historico.listar(db, nueva.id, "SER1", True, 1, 25)
        assert lista["total"] == 1 and lista["ordenes"][0]["id"] == oid
        caso = historico.expediente(db, nueva.id, oid)
        assert caso["equipos"][0]["serie"] == "SER1"
        assert caso["pendientes"] == [caso["equipos"][0]["id"]]
        assert historico.expediente(db, nueva.id, ajena.id) is None
        assert current_tenant_id.get() == nueva.id
    finally:
        current_tenant_id.reset(token)


def test_archivo_rechaza_ordenes_fuera_del_corte(db_session):
    db = db_session
    empresa = preparar_empresa(db, "Evocomputo", "900222333")
    db.add(RepairOrder(company_id=empresa.id, order_number="REP-2027",
                       issue_date=datetime(2027, 1, 2, tzinfo=timezone.utc)))
    db.commit()
    with pytest.raises(ValueError, match="órdenes desde 2027"):
        archivar_empresa(db, empresa.id, empresa.nit, 2026, "Operador", "Corte")
    assert empresa.nit == "900222333" and empresa.is_active


def test_token_anterior_de_empresa_archivada_no_accede(client, auth_headers, db_session, test_company):
    archivar_empresa(db_session, test_company.id, test_company.nit, 2026, "Operador", "Corte")
    assert client.get("/api/v1/users/me", headers=auth_headers).status_code == 403
    respuesta = client.get("/api/v1/companies/", headers=auth_headers)
    assert respuesta.status_code == 403


def test_atencion_nueva_no_modifica_recepcion_archivada(db_session, monkeypatch):
    from app.models.sql.fiscal_period import FiscalPeriod
    from app.schemas.atencion_historica import RegistroAtencion

    db = db_session
    anterior = preparar_empresa(db, "Evocomputo", "900222333")
    orden = RepairOrder(company_id=anterior.id, order_number="REP-2026", status="RECEIVED",
                        issue_date=datetime(2026, 8, 1, tzinfo=timezone.utc))
    db.add(orden)
    db.flush()
    equipo = RepairItem(repair_order_id=orden.id, description="Equipo", serial_number="SER")
    db.add(equipo)
    db.commit()
    oid, eid = orden.id, equipo.id
    archivar_empresa(db, anterior.id, anterior.nit, 2026, "Operador", "Corte")
    nueva = preparar_empresa(db, "Evocomputo 2027", "900222333")
    db.add(FiscalPeriod(company_id=nueva.id, start_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
                        end_date=datetime(2027, 12, 31, 23, 59, tzinfo=timezone.utc), is_closed=False))
    db.commit()
    monkeypatch.setattr(historico, "hoy_bogota", lambda: date(2027, 1, 10))
    token = current_tenant_id.set(nueva.id)
    try:
        historico.registrar(db, nueva.id, 1, oid, RegistroAtencion(
            tipo="entrega", fecha=date(2027, 1, 3), equipo_original_id=eid, detalle="Constancia",
        ))
        assert historico.expediente(db, nueva.id, oid)["pendientes"] == []
        assert orden.status == "RECEIVED" and orden.actual_delivery_date is None
        assert current_tenant_id.get() == nueva.id
    finally:
        current_tenant_id.reset(token)
