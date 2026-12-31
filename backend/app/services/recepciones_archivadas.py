"""Lectura de recepciones de una empresa archivada en la misma base."""

from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.tenant_context import current_tenant_id
from app.models.sql.company import Company
from app.models.sql.partners import Partner
from app.models.sql.repair import RepairOrder, RepairItem, Warranty
from app.services.archivo_empresa import buscar_archivo

BOGOTA = ZoneInfo("America/Bogota")


@contextmanager
def contexto_archivo(empresa_id):
    token = current_tenant_id.set(empresa_id)
    try:
        yield
    finally:
        current_tenant_id.reset(token)


def origen_local(db, empresa_id):
    empresa = db.get(Company, empresa_id)
    archivo = buscar_archivo(db, empresa) if empresa else None
    return archivo.company_id if archivo and archivo.company_id != empresa_id else None


def leer_ordenes(db, origen, oid=None):
    with contexto_archivo(origen):
        consulta = db.query(RepairOrder).filter(
            RepairOrder.company_id == origen,
            RepairOrder.issue_date >= datetime(2026, 1, 1, tzinfo=BOGOTA),
            RepairOrder.issue_date < datetime(2027, 1, 1, tzinfo=BOGOTA),
        )
        if oid is not None:
            consulta = consulta.filter(RepairOrder.id == oid)
        ordenes = consulta.order_by(RepairOrder.issue_date.desc(), RepairOrder.id.desc()).all()
        if not ordenes:
            return []
        ids = [o.id for o in ordenes]
        equipos = {}
        for item in db.query(RepairItem).filter(RepairItem.repair_order_id.in_(ids)).order_by(RepairItem.id):
            equipos.setdefault(item.repair_order_id, []).append(item)
        terceros = {
            p.id: p.name for p in db.query(Partner).filter(
                Partner.company_id == origen, Partner.id.in_([o.partner_id for o in ordenes if o.partner_id])
            )
        }
        return [
            dict(id=o.id, numero=o.order_number, cliente=terceros.get(o.partner_id),
                 recepcion=o.issue_date, estado=o.status, entrega_real=o.actual_delivery_date,
                 garantia_aplicada=o.warranty_applied, problema=o.problem_description,
                 diagnostico=o.diagnosis, notas=o.service_notes,
                 entrega_estimada=o.expected_delivery_date,
                 equipos=[e.id for e in equipos.get(o.id, [])] or None,
                 series=", ".join(e.serial_number for e in equipos.get(o.id, []) if e.serial_number) or None)
            for o in ordenes
        ]


def leer_expediente(db, origen, oid):
    with contexto_archivo(origen):
        orden = next((o for o in leer_ordenes(db, origen, oid) if o["id"] == oid), None)
        if not orden:
            return None
        equipos = [
            dict(id=e.id, descripcion=e.description, serie=e.serial_number, modelo=e.model,
                 marca=e.brand, garantia_estado=e.warranty_status, falla=e.issue_reported)
            for e in db.query(RepairItem).filter_by(repair_order_id=oid).order_by(RepairItem.id)
        ]
        garantias = [
            dict(tipo=g.warranty_type, inicio=g.start_date, fin=g.end_date, estado=g.status,
                 descripcion=g.description, reclamacion=g.claim_description,
                 condiciones=g.terms_and_conditions, resolucion=g.claim_resolution)
            for g in db.query(Warranty).filter_by(company_id=origen, repair_order_id=oid)
            .order_by(Warranty.start_date, Warranty.id)
        ]
        return dict(orden=orden, equipos=equipos, garantias=garantias)
