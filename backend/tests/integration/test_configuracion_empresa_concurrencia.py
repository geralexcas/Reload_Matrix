"""Bloqueos reales de finalización sobre PostgreSQL desechable."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier

import pytest
from sqlalchemy.orm import Session

from app.models.sql.company import Company
from app.models.sql.audit import AuditLog
from app.services import configuracion_empresa as servicio

pytestmark = pytest.mark.skipif(os.getenv("TEST_DB") != "postgres", reason="Requiere PostgreSQL")


def test_dos_finalizaciones_registran_un_evento(db_session, test_user):
    empresa = Company(name="Prueba concurrente", nit="900333333", dv="1",
                      legal_representative="Prueba", fecha_inicio_actividades=date(2026, 1, 1),
                      regimen="COMUN", responsable_iva=False,
                      capacidades=servicio.validar_capacidades(["inventario", "pos", "facturacion_basica"]))
    db_session.add(empresa)
    db_session.commit()
    cid, actor, motor = empresa.id, test_user.id, db_session.get_bind()
    barrera = Barrier(2)

    def finalizar():
        with Session(motor) as db:
            barrera.wait(timeout=10)
            fila = servicio.bloquear(db, cid)
            servicio.finalizar(db, fila, actor, 1)
            db.commit()

    with ThreadPoolExecutor(max_workers=2) as grupo:
        futuros = [grupo.submit(finalizar) for _ in range(2)]
        for futuro in futuros:
            futuro.result(timeout=20)
    db_session.expire_all()
    assert db_session.get(Company, cid).estado_configuracion == "completada"
    assert db_session.query(AuditLog).filter_by(company_id=cid, entity_type="ConfiguracionEmpresa").count() == 1
