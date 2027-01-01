"""Contratos de configuración inicial de empresas."""
import json
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.v1.deps import (
    get_current_active_user,
    require_permission,
    verify_company_membership,
)
from app.core.database import get_db
from app.models.sql.company import Company
from app.models.sql.user import User
from app.services import configuracion_empresa as servicio

router = APIRouter()
Empresa = Annotated[Company, Depends(verify_company_membership)]
Lector = Annotated[User, Depends(require_permission("company", "read"))]
Editor = Annotated[User, Depends(require_permission("company", "update"))]
Actor = Annotated[User, Depends(get_current_active_user)]
Sesion = Annotated[Session, Depends(get_db)]
Version = Annotated[str | None, Header()]


class DatosPerfil(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=1, max_length=255)
    nit: str | None = Field(None, max_length=20)
    dv: str | None = Field(None, max_length=1)
    legal_representative: str | None = Field(None, min_length=1, max_length=255)
    address: str | None = Field(None, max_length=500)
    phone: str | None = Field(None, max_length=50)
    email: EmailStr | None = None
    regimen: str | None = None
    fecha_inicio_actividades: date | None = None
    responsable_iva: bool | None = None
    resolucion_facturacion: str | None = Field(None, max_length=100)
    slogan: str | None = Field(None, max_length=255)
    website: str | None = Field(None, max_length=255)
    invoice_footer_note: str | None = None
    repair_footer_note: str | None = None


class Guardado(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datos: DatosPerfil
    motivo: str | None = Field(None, max_length=500)


class Motivo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(..., min_length=1, max_length=500)


class Capacidades(Motivo):
    capacidades: list[str]


def leer_version(etag):
    if etag is None:
        raise HTTPException(428, "Se requiere If-Match")
    try:
        valor = int(etag.strip('"'))
        if valor < 1:
            raise ValueError
        return valor
    except ValueError:
        raise HTTPException(400, "Versión inválida")


def responder(empresa, response):
    response.headers["ETag"] = f'"{empresa.version_configuracion}"'
    return servicio.estado(empresa)


def ejecutar(db, accion):
    try:
        accion()
        db.commit()
    except servicio.ConflictoConfiguracion as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        try:
            detalle = json.loads(str(exc))
        except (ValueError, TypeError):
            detalle = str(exc)
        raise HTTPException(422, detalle) from exc
    except Exception:
        db.rollback()
        raise


@router.get("/{company_id}/configuracion-inicial")
def consultar(response: Response, empresa: Empresa, actor: Lector):
    return responder(empresa, response)


@router.patch("/{company_id}/configuracion-inicial")
def guardar(datos: Guardado, response: Response, empresa: Empresa, actor: Editor,
            db: Sesion, if_match: Version = None):
    version = leer_version(if_match)
    if not (actor.is_superuser and not actor.company_id) and "company:read" not in [p.name for p in actor.permissions]:
        raise HTTPException(403, "Se requiere permiso de lectura")
    cambios = datos.datos.model_dump(exclude_unset=True)
    obligatorios = {"name", "nit", "dv", "legal_representative", "regimen", "fecha_inicio_actividades"}
    if any(cambios.get(c) is None for c in obligatorios & cambios.keys()):
        raise HTTPException(422, "No se pueden borrar campos obligatorios")
    if "regimen" in cambios and cambios["regimen"] not in ("COMUN", "SIMPLE", "ESPECIAL", "NO_RESPONSABLE"):
        raise HTTPException(422, "Régimen inválido")
    if "email" in cambios and cambios["email"] is not None:
        cambios["email"] = str(cambios["email"])
    empresa = servicio.bloquear(db, empresa.id)
    ejecutar(db, lambda: servicio.guardar(db, empresa, cambios, actor.id, version, datos.motivo))
    return responder(empresa, response)


@router.post("/{company_id}/configuracion-inicial/finalizar")
def finalizar(response: Response, empresa: Empresa, actor: Editor, db: Sesion, if_match: Version = None):
    if not actor.company_id or actor.company_id != empresa.id:
        raise HTTPException(403, "Solo el administrador de la empresa puede finalizar")
    if "company:read" not in [p.name for p in actor.permissions]:
        raise HTTPException(403, "Se requiere permiso de lectura")
    version = leer_version(if_match)
    empresa = servicio.bloquear(db, empresa.id)
    ejecutar(db, lambda: servicio.finalizar(db, empresa, actor.id, version))
    return responder(empresa, response)


@router.post("/{company_id}/configuracion-inicial/solicitar-revision")
def revisar(datos: Motivo, response: Response, empresa: Empresa, actor: Editor,
            db: Sesion, if_match: Version = None):
    version = leer_version(if_match)
    empresa = servicio.bloquear(db, empresa.id)
    ejecutar(db, lambda: servicio.solicitar_revision(db, empresa, actor.id, version, datos.motivo))
    return responder(empresa, response)


@router.put("/{company_id}/capacidades")
def capacidades(datos: Capacidades, response: Response, empresa: Empresa, actor: Actor,
                db: Sesion, if_match: Version = None):
    if not actor.is_superuser or actor.company_id:
        raise HTTPException(403, "Solo la plataforma puede modificar capacidades")
    version = leer_version(if_match)
    empresa = servicio.bloquear(db, empresa.id)
    ejecutar(db, lambda: servicio.cambiar_capacidades(db, empresa, actor.id, version, datos.capacidades, datos.motivo))
    return responder(empresa, response)
