"""Consulta la orden original y registra las atenciones en la base operativa."""

from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
from urllib.parse import urlparse

import psycopg2
from psycopg2.extras import RealDictCursor
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.services.recepciones_archivadas import origen_local, leer_ordenes, leer_expediente
from app.models.sql.atencion_historica import AtencionHistorica
from app.services.accounting_integrity import require_period
from app.services.fiscal_rules import local_day


class ArchivoNoDisponible(Exception):
    pass


class OrdenSinEntregaPendiente(Exception):
    pass


def hoy_bogota():
    return local_day(datetime.now(timezone.utc))


def consulta_archivo(sentencia, valores=()):
    url = settings.EVOCOMPUTO_ARCHIVO_URL
    destino = urlparse(url)
    if (destino.scheme != "postgresql" or destino.hostname not in ("127.0.0.1", "::1", "localhost")
            or destino.path != "/evocomputo_2026"):
        raise ArchivoNoDisponible
    try:
        with closing(psycopg2.connect(url, connect_timeout=3)) as conexion:
            conexion.set_session(readonly=True)
            with conexion.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(sentencia, valores)
                return cursor.fetchall()
    except psycopg2.Error:
        raise ArchivoNoDisponible from None


def validar_archivo(db, empresa):
    if origen_local(db, empresa.id):
        return True
    if not settings.EVOCOMPUTO_ARCHIVO_URL:
        return False
    conexion = db.get_bind()
    if conexion.dialect.name == "postgresql" and conexion.engine.url.database != "evocomputo_2027":
        return False
    return bool(consulta_archivo(
        "SELECT 1 FROM empresa_archivada WHERE nit = %s AND dv = %s",
        (empresa.nit, empresa.dv),
    ))


def ids_pendientes(orden, equipos, entregas):
    if orden["entrega_real"] or orden["estado"] in ("DELIVERED", "CANCELLED"):
        return []
    return [equipo for equipo in (equipos or [None]) if equipo not in entregas]


def listar(db, cid, buscar, solo_pendientes, pagina, limite):
    patron = "%" + buscar.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
    origen = origen_local(db, cid)
    if origen:
        texto = buscar.casefold()
        ordenes = [
            o for o in leer_ordenes(db, origen)
            if not texto or any(texto in (o[k] or "").casefold() for k in ("numero", "cliente", "series"))
        ]
    else:
        ordenes = consulta_archivo("""
            SELECT o.id, o.numero, o.cliente, o.recepcion, o.estado, o.entrega_real,
                   (SELECT array_agg(e.id ORDER BY e.id) FROM equipos e WHERE e.orden_id = o.id) equipos,
                   (SELECT string_agg(e.serie, ', ' ORDER BY e.id) FROM equipos e WHERE e.orden_id = o.id) series
            FROM ordenes o
            WHERE o.numero ILIKE %(patron)s ESCAPE '!'
               OR coalesce(o.cliente, '') ILIKE %(patron)s ESCAPE '!'
               OR EXISTS (SELECT 1 FROM equipos e WHERE e.orden_id = o.id AND e.serie ILIKE %(patron)s ESCAPE '!')
            ORDER BY o.recepcion DESC, o.id DESC
        """, {"patron": patron})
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
    if origen:
        datos = leer_expediente(db, origen, oid)
        if datos is None:
            return None
        orden, equipos, garantias = datos["orden"], datos["equipos"], datos["garantias"]
    else:
        ordenes = consulta_archivo("""
            SELECT id, numero, cliente, recepcion, estado, entrega_real, garantia_aplicada
            FROM ordenes WHERE id = %s
        """, (oid,))
        if not ordenes:
            return None
        orden = ordenes[0]
        equipos = consulta_archivo("""
            SELECT id, descripcion, serie, modelo, marca, garantia_estado
            FROM equipos WHERE orden_id = %s ORDER BY id
        """, (oid,))
        garantias = consulta_archivo("""
            SELECT tipo, inicio, fin, estado, descripcion, reclamacion
            FROM garantias WHERE orden_id = %s ORDER BY inicio, id
        """, (oid,))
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
