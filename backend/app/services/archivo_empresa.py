"""Archivo supervisado de la identidad y recepciones de una empresa."""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError

from app.core.tenant_context import current_tenant_id
from app.models.sql.repair import RepairOrder

from app.models.sql.company import Company
from app.models.sql.company_archive import CompanyArchive


def archivar_empresa(db, empresa_id, nit_esperado, anio, responsable, motivo):
    """Libera el NIT operativo y conserva la identidad y todos los documentos."""
    if not responsable.strip() or not motivo.strip() or anio != 2026:
        raise ValueError("Indique responsable, motivo y el año de archivo 2026")
    empresa = db.query(Company).filter(Company.id == empresa_id).with_for_update().first()
    if not empresa or not empresa.nit or empresa.nit != nit_esperado:
        raise ValueError("La empresa o el NIT esperado no coincide")
    if db.get(CompanyArchive, empresa_id):
        raise ValueError("La empresa ya está archivada")
    token = current_tenant_id.set(empresa_id)
    try:
        futuras = db.query(RepairOrder.id).filter(
            RepairOrder.company_id == empresa_id,
            RepairOrder.issue_date >= datetime(2027, 1, 1, tzinfo=ZoneInfo("America/Bogota")),
        ).first()
    finally:
        current_tenant_id.reset(token)
    if futuras:
        raise ValueError("Existen órdenes desde 2027. Revise el corte antes de archivar")
    archivo = CompanyArchive(
        company_id=empresa.id, nit_original=empresa.nit, dv_original=empresa.dv,
        anio=anio, responsable=responsable.strip(), motivo=motivo.strip(),
    )
    db.add(archivo)
    empresa.nit = None
    empresa.is_active = False
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ValueError("Ya existe un archivo para ese NIT y año") from None
    return archivo


def empresa_archivada(db, empresa_id):
    return db.get(CompanyArchive, empresa_id) is not None


def buscar_archivo(db, empresa):
    if not empresa.nit:
        return None
    return db.query(CompanyArchive).filter_by(
        nit_original=empresa.nit, dv_original=empresa.dv, anio=2026,
    ).one_or_none()
