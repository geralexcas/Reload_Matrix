from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_permission, verify_company_membership
from app.core.database import get_db
from app.schemas.atencion_historica import AtencionRegistrada, RegistroAtencion
from app.services import atenciones_historicas as servicio

router = APIRouter()


def verificar_archivo(db, empresa):
    try:
        return servicio.validar_archivo(db, empresa)
    except servicio.ArchivoNoDisponible:
        raise HTTPException(503, "El archivo de órdenes 2026 no está disponible") from None


def empresa_con_archivo(empresa=Depends(verify_company_membership), db: Session = Depends(get_db)):
    if not verificar_archivo(db, empresa):
        raise HTTPException(404, "El archivo 2026 no está habilitado para esta empresa")
    return empresa


@router.get("/disponibilidad", dependencies=[Depends(require_permission("repair", "read"))])
def disponibilidad(empresa=Depends(verify_company_membership), db: Session = Depends(get_db)):
    return {"disponible": verificar_archivo(db, empresa)}


@router.get("/ordenes", dependencies=[Depends(require_permission("repair", "read"))])
def ordenes(
    buscar: str = Query("", max_length=100), pendientes: bool = False,
    pagina: int = Query(1, ge=1, le=10000), limite: int = Query(25, ge=1, le=100),
    empresa=Depends(empresa_con_archivo), db: Session = Depends(get_db),
):
    try:
        return servicio.listar(db, empresa.id, buscar.strip(), pendientes, pagina, limite)
    except servicio.ArchivoNoDisponible:
        raise HTTPException(503, "El archivo de órdenes 2026 no está disponible") from None


@router.get("/ordenes/{orden_id}", dependencies=[Depends(require_permission("repair", "read"))])
def detalle(orden_id: int, empresa=Depends(empresa_con_archivo), db: Session = Depends(get_db)):
    try:
        resultado = servicio.expediente(db, empresa.id, orden_id)
    except servicio.ArchivoNoDisponible:
        raise HTTPException(503, "El archivo de órdenes 2026 no está disponible") from None
    if resultado is None:
        raise HTTPException(404, "Orden original inexistente")
    resultado["atenciones"] = [
        AtencionRegistrada.model_validate(item) for item in resultado["atenciones"]
    ]
    return resultado


@router.post("/ordenes/{orden_id}/atenciones", response_model=AtencionRegistrada, status_code=201)
def registrar(
    orden_id: int, datos: RegistroAtencion, empresa=Depends(empresa_con_archivo),
    actor=Depends(require_permission("repair", "update")), db: Session = Depends(get_db),
):
    try:
        return servicio.registrar(db, empresa.id, actor.id, orden_id, datos)
    except LookupError:
        raise HTTPException(404, "Orden original inexistente") from None
    except servicio.OrdenSinEntregaPendiente:
        raise HTTPException(409, "El equipo no tiene una entrega pendiente") from None
    except servicio.ArchivoNoDisponible:
        raise HTTPException(503, "El archivo de órdenes 2026 no está disponible") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
