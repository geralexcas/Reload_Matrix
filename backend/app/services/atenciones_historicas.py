"""Consulta la orden original y registra las atenciones en la base operativa."""

from collections import defaultdict
from datetime import date, datetime, timezone

from sqlalchemy.exc import IntegrityError

from app.services.recepciones_archivadas import origen_local, leer_ordenes, leer_expediente
from app.models.sql.atencion_historica import AtencionHistorica
from app.services.accounting_integrity import require_period
from app.services.fiscal_rules import local_day


class OrdenSinEntregaPendiente(Exception):
    pass


def hoy_bogota():
    return local_day(datetime.now(timezone.utc))


def validar_archivo(db, empresa):
    return origen_local(db, empresa.id) is not None


def ids_pendientes(orden, equipos, entregas):
    if orden["entrega_real"] or orden["estado"] in ("DELIVERED", "CANCELLED"):
        return []
    return [equipo for equipo in (equipos or [None]) if equipo not in entregas]


def listar(db, cid, buscar, solo_pendientes, pagina, limite):
    origen = origen_local(db, cid)
    if origen is None:
        return {"ordenes": [], "total": 0}
    texto = buscar.casefold()
    ordenes = [
        o for o in leer_ordenes(db, origen)
        if not texto or any(texto in (o[k] or "").casefold() for k in ("numero", "cliente", "series"))
    ]
    entregas = defaultdict(set)
    if ordenes:
        for oid, eid in db.query(
            AtencionHistorica.orden_original_id, AtencionHistorica.equipo_original_id
        ).filter(
            AtencionHistorica.company_id == cid, AtencionHistorica.tipo == "entrega",
            AtencionHistorica.orden_original_id.in_([o["id"] for o in ordenes]),
        ):
            entregas[oid].add(eid)
    resultados = []
    for orden in ordenes:
        pendientes = ids_pendientes(orden, orden["equipos"], entregas[orden["id"]])
        if not solo_pendientes or pendientes:
            resultados.append({**orden, "pendientes": len(pendientes)})
    inicio = (pagina - 1) * limite
    return {"ordenes": resultados[inicio:inicio + limite], "total": len(resultados)}


def expediente(db, cid, oid):
    origen = origen_local(db, cid)
    if origen is None:
        return None
    datos = leer_expediente(db, origen, oid)
    if datos is None:
        return None
    orden, equipos, garantias = datos["orden"], datos["equipos"], datos["garantias"]
    atenciones = db.query(AtencionHistorica).filter_by(company_id=cid, orden_original_id=oid).order_by(
        AtencionHistorica.fecha.desc(), AtencionHistorica.id.desc(),
    ).all()
    entregas = {item.equipo_original_id for item in atenciones if item.tipo == "entrega"}
    return dict(orden=orden, equipos=equipos, garantias=garantias, atenciones=atenciones,
                pendientes=ids_pendientes(orden, [e["id"] for e in equipos], entregas))


def registrar(db, cid, actor, oid, datos):
    if datos.fecha < date(2027, 1, 1) or datos.fecha > hoy_bogota():
        raise ValueError("Seleccione una fecha desde el 1 de enero de 2027 y hasta hoy")
    require_period(db, cid, datos.fecha)
    caso = expediente(db, cid, oid)
    if caso is None:
        raise LookupError
    equipos = {item["id"]: item for item in caso["equipos"]}
    equipo = equipos.get(datos.equipo_original_id)
    if (equipos and equipo is None) or (not equipos and datos.equipo_original_id is not None):
        raise ValueError("Seleccione un equipo de la orden original")
    if datos.tipo == "entrega" and datos.equipo_original_id not in caso["pendientes"]:
        raise OrdenSinEntregaPendiente
    item = AtencionHistorica(
        company_id=cid, actor_id=actor, orden_original_id=oid,
        numero_original=caso["orden"]["numero"], serie_original=equipo["serie"] if equipo else None,
        **datos.model_dump(),
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        causa = getattr(exc.orig, "diag", None)
        if getattr(causa, "constraint_name", "") in (
            "uq_repair_hist_entrega_equipo", "uq_repair_hist_entrega_sin_equipo",
        ):
            raise OrdenSinEntregaPendiente from None
        raise
    db.refresh(item)
    return item
