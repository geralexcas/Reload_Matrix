"""Reglas de configuración inicial y capacidades de empresa."""
import json
import re
from datetime import UTC, datetime

from app.core.audit import log_audit
from app.models.sql.company import Company
from app.models.sql.invoicing import Invoice
from app.models.sql.repair import RepairOrder

BASE = frozenset(("inventario", "pos", "facturacion_basica"))
COMBINACIONES = (BASE, BASE | {"contabilidad"}, BASE | {"taller"}, BASE | {"contabilidad", "taller"})


class ConflictoConfiguracion(ValueError):
    pass


def validar_capacidades(capacidades):
    if not isinstance(capacidades, list) or any(not isinstance(c, str) for c in capacidades):
        raise ValueError("Seleccione capacidades válidas")
    conjunto = frozenset(capacidades)
    if len(conjunto) != len(capacidades) or conjunto not in COMBINACIONES:
        raise ValueError("La combinación de capacidades no es válida")
    return sorted(conjunto)


def digito_nit(nit):
    if not isinstance(nit, str) or not re.fullmatch(r"[0-9]{5,20}", nit):
        return None
    pesos = (71, 67, 59, 53, 47, 43, 41, 37, 29, 23, 19, 17, 13, 7, 3)
    resto = sum(int(d) * pesos[i % len(pesos)] for i, d in enumerate(reversed(nit))) % 11
    return "0" if resto == 0 else "K" if resto == 1 else str(11 - resto)


def pendientes(empresa):
    errores = {}
    for campo in ("name", "nit", "dv", "legal_representative", "fecha_inicio_actividades", "regimen"):
        valor = getattr(empresa, campo)
        if valor is None or isinstance(valor, str) and not valor.strip():
            errores[campo] = "Este dato es obligatorio"
    esperado = digito_nit(empresa.nit)
    if esperado is None:
        errores["nit"] = "Ingrese un NIT válido"
    if esperado not in tuple("0123456789") or empresa.dv != esperado:
        errores["dv"] = "El dígito debe ser numérico y corresponder al NIT"
    if empresa.responsable_iva is None:
        errores["responsable_iva"] = "Indique si la empresa es responsable de IVA"
    try:
        validar_capacidades(empresa.capacidades)
    except ValueError:
        errores["capacidades"] = "La plataforma debe asignar capacidades válidas"
    return errores


def estado(empresa):
    return {
        "id": empresa.id, "name": empresa.name, "nit": empresa.nit, "dv": empresa.dv,
        "legal_representative": empresa.legal_representative, "address": empresa.address,
        "phone": empresa.phone, "email": empresa.email, "regimen": empresa.regimen,
        "fecha_inicio_actividades": empresa.fecha_inicio_actividades,
        "resolucion_facturacion": empresa.resolucion_facturacion, "slogan": empresa.slogan,
        "website": empresa.website, "invoice_footer_note": empresa.invoice_footer_note,
        "repair_footer_note": empresa.repair_footer_note, "logo_url": empresa.logo_url,
        "responsable_iva": empresa.responsable_iva, "estado": empresa.estado_configuracion,
        "capacidades": empresa.capacidades, "revision_solicitada": empresa.revision_solicitada,
        "pendientes": pendientes(empresa), "version": empresa.version_configuracion,
    }


def bloquear(db, empresa_id):
    return db.query(Company).filter(Company.id == empresa_id).populate_existing().with_for_update().one()


def comprobar_version(empresa, version):
    if empresa.version_configuracion != version:
        raise ConflictoConfiguracion("La empresa cambió. Revise los datos antes de guardar")


def registrar(db, empresa, actor, accion, motivo=None, anteriores=None, nuevos=None):
    log_audit(db, actor, empresa.id, "UPDATE", "ConfiguracionEmpresa", empresa.id,
              old_values=anteriores,
              new_values={"accion": accion, "version": empresa.version_configuracion,
                          "motivo": motivo, "cambios": nuevos})


def avanzar(empresa):
    empresa.version_configuracion += 1
    empresa.ultima_finalizacion_base = None


def tiene_documentos(db, empresa_id):
    return bool(db.query(Invoice.id).filter(Invoice.company_id == empresa_id, Invoice.status != "DRAFT").first()
                or db.query(RepairOrder.id).filter(RepairOrder.company_id == empresa_id).first())


def validar_edicion(db, empresa, datos):
    identidad = ("name", "nit", "dv")
    cambios = {c: datos[c] for c in identidad if c in datos and datos[c] != getattr(empresa, c)}
    if cambios and tiene_documentos(db, empresa.id):
        raise ValueError("No se puede cambiar la identidad de una empresa con documentos emitidos")
    if cambios.get("nit") and db.query(Company.id).filter(
        Company.nit == cambios["nit"], Company.id != empresa.id
    ).first():
        raise ValueError("El NIT ya está registrado")
    if "nit" in cambios or "dv" in cambios:
        nit = datos.get("nit", empresa.nit)
        dv = datos.get("dv", empresa.dv)
        if digito_nit(nit) != dv:
            raise ValueError("El dígito de verificación no corresponde al NIT")


def guardar(db, empresa, datos, actor, version, motivo=None):
    comprobar_version(empresa, version)
    validar_edicion(db, empresa, datos)
    cambios = {k: v for k, v in datos.items() if getattr(empresa, k) != v}
    if not cambios:
        return
    sensible = bool(set(cambios) & {"name", "nit", "dv"})
    if sensible and not motivo:
        raise ValueError("Indique el motivo del cambio de identidad")
    anteriores = {c: getattr(empresa, c) for c in ("name", "nit", "dv") if c in cambios}
    nuevos = {c: cambios[c] for c in anteriores}
    for campo, valor in cambios.items():
        setattr(empresa, campo, valor)
    if empresa.estado_configuracion == "completada" and pendientes(empresa):
        raise ValueError("El perfil completado debe conservar sus datos obligatorios")
    avanzar(empresa)
    registrar(db, empresa, actor, "guardar", motivo, anteriores or None, nuevos or None)


def finalizar(db, empresa, actor, version):
    if (empresa.estado_configuracion == "completada" and not empresa.revision_solicitada
            and empresa.ultima_finalizacion_base == version):
        return
    comprobar_version(empresa, version)
    if empresa.estado_configuracion == "completada" and not empresa.revision_solicitada:
        return
    errores = pendientes(empresa)
    if errores:
        raise ValueError(json.dumps(errores, ensure_ascii=False))
    empresa.estado_configuracion = "completada"
    empresa.revision_solicitada = False
    empresa.configuracion_completada_en = datetime.now(UTC)
    empresa.configuracion_completada_por = actor
    empresa.version_configuracion += 1
    empresa.ultima_finalizacion_base = version
    registrar(db, empresa, actor, "finalizar")


def solicitar_revision(db, empresa, actor, version, motivo):
    comprobar_version(empresa, version)
    if empresa.estado_configuracion == "pendiente":
        raise ValueError("La empresa ya está pendiente de configuración")
    if not motivo.strip():
        raise ValueError("Indique el motivo de la revisión")
    if empresa.revision_solicitada:
        return
    empresa.revision_solicitada = True
    avanzar(empresa)
    registrar(db, empresa, actor, "solicitar_revision", motivo)


def cambiar_capacidades(db, empresa, actor, version, capacidades, motivo):
    comprobar_version(empresa, version)
    nuevas = validar_capacidades(capacidades)
    if not motivo.strip():
        raise ValueError("Indique el motivo del cambio de capacidades")
    if empresa.capacidades == nuevas:
        return
    anteriores = empresa.capacidades
    empresa.capacidades = nuevas
    if empresa.estado_configuracion != "pendiente":
        empresa.revision_solicitada = True
    avanzar(empresa)
    registrar(db, empresa, actor, "capacidades", motivo, {"capacidades": anteriores}, {"capacidades": nuevas})
