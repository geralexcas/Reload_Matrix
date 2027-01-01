import logging
import os
import uuid
from urllib.parse import unquote
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Header
from sqlalchemy.orm import Session
from typing import List

logger = logging.getLogger("app")

from app.models.sql import company as company_model
from app.models.sql import user as user_model
from app.schemas import company as company_schema
from app.schemas import dian_billing as db_schema
from app.core.database import get_db
from app.core import security
from app.core.config import settings
from app.services import accounting_service
from app.services import dian_billing_range_service as dbr_service
from app.api.v1.deps import verify_company_membership, require_permission, get_current_platform_admin, exigir_operacion_empresa
from app.core.tenant_context import current_tenant_id
from app.services.permission_service import assign_role_permissions, seed_permissions
from app.services import configuracion_empresa as configuracion
from app.api.v1.routers.configuracion_empresa import leer_version, ejecutar

router = APIRouter()
operacion_facturacion = Depends(exigir_operacion_empresa("facturacion_basica"))
editor_empresa = Depends(require_permission("company", "update"))


@router.post(
    "/",
    response_model=company_schema.CompanyResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_company(
    company: company_schema.CompanyCreate,
    db: Session = Depends(get_db),
    platform_admin: user_model.User = Depends(get_current_platform_admin),
):
    try:
        capacidades = configuracion.validar_capacidades(company.capacidades)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if db.query(company_model.Company.id).filter(company_model.Company.nit == company.nit).first():
        raise HTTPException(400, "El NIT ya está registrado")
    datos = company.model_dump(exclude={"admin_user", "capacidades"})
    db_company = company_model.Company(**datos, capacidades=capacidades, estado_configuracion="pendiente")
    token = None
    try:
        db.add(db_company)
        db.flush()
        if company.admin_user:
            usuario = company.admin_user
            nombre = usuario.username or usuario.email
            if db.query(user_model.User.id).filter(
                (user_model.User.email == usuario.email) | (user_model.User.username == nombre)
            ).first():
                raise HTTPException(400, "El correo o usuario del administrador ya existe")
            admin = user_model.User(
                email=usuario.email, username=nombre, hashed_password=security.get_password_hash(usuario.password),
                full_name=usuario.full_name, is_active=True, is_superuser=True,
                role="ADMINISTRADOR", company_id=db_company.id,
            )
            db.add(admin)
            db.flush()
            seed_permissions(db, commit=False)
            assign_role_permissions(db, admin, commit=False)
        token = current_tenant_id.set(db_company.id)
        accounting_service.AccountingService(db).create_default_chart_of_accounts(
            db_company.id, ajustar_iva_heredado=False
        )
        from app.models.sql.invoicing import InvoiceResolution
        for tipo, prefijo in (("SALE", "INV-"), ("REPAIR", "REP-")):
            db.add(InvoiceResolution(company_id=db_company.id, resolution_type=tipo,
                                     prefix=prefijo, start_number=1, current_number=1, is_active=True))
        configuracion.registrar(db, db_company, platform_admin.id, "alta")
        db.commit()
        db.refresh(db_company)
        return db_company
    except Exception:
        db.rollback()
        raise
    finally:
        if token is not None:
            current_tenant_id.reset(token)


@router.patch("/{company_id}/toggle-active", response_model=company_schema.CompanyResponse)
def toggle_company_active(
    company_id: int,
    platform_admin: user_model.User = Depends(get_current_platform_admin),
    db: Session = Depends(get_db),
):
    """Activate or deactivate a tenant (platform admin only)."""
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")
    from app.models.sql.company_archive import CompanyArchive
    if db.get(CompanyArchive, company_id):
        raise HTTPException(status_code=403, detail="La empresa está archivada")
    db_company.is_active = not db_company.is_active
    db.commit()
    db.refresh(db_company)
    return db_company


@router.post("/{company_id}/logo")
def upload_company_logo(
    company_id: int,
    file: UploadFile = File(...),
    if_match: str | None = Header(None),
    company_dep: company_model.Company = Depends(verify_company_membership),
    actor: user_model.User = editor_empresa,
    db: Session = Depends(get_db),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")

    if file.content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(
            status_code=400,
            detail="Only JPEG, PNG and WebP images are allowed",
        )

    content = file.file.read()
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="File size must be less than 2MB",
        )

    empresa = configuracion.bloquear(db, company_id)
    try:
        configuracion.comprobar_version(empresa, leer_version(if_match))
    except configuracion.ConflictoConfiguracion as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[file.content_type]
    filename = f"{uuid.uuid4()}{ext}"
    logo_dir = os.path.join(settings.UPLOAD_DIR, "logos")
    try:
        os.makedirs(logo_dir, exist_ok=True)
    except PermissionError:
        logger.error(
            f"Permission denied creating logo directory '{logo_dir}'. "
            f"Ensure the directory exists and is writable by the application user."
        )
        raise HTTPException(
            status_code=500,
            detail="Server cannot save uploaded files. Contact the administrator to fix upload directory permissions.",
        )
    filepath = os.path.join(logo_dir, filename)

    with open(filepath, "wb") as f:
        f.write(content)

    try:
        db_company.logo_url = f"/uploads/logos/{filename}"
        configuracion.avanzar(db_company)
        configuracion.registrar(db, db_company, actor.id, "logo")
        db.commit()
        db.refresh(db_company)
    except Exception:
        db.rollback()
        os.remove(filepath)
        raise
    return {"logo_url": db_company.logo_url, "version": db_company.version_configuracion}


@router.get("/", response_model=List[company_schema.CompanyResponse])
def read_companies(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("company", "read")),
):
    # Platform admin sees all; tenant users see only their own
    query = db.query(company_model.Company)
    if current_user.is_superuser and not current_user.company_id:
        pass
    elif current_user.company_id:
        query = query.filter(company_model.Company.id == current_user.company_id)
    else:
        raise HTTPException(status_code=403, detail="User has no company assigned")
    companies = query.offset(skip).limit(limit).all()
    if current_user.is_superuser and not current_user.company_id and companies:
        ids = [empresa.id for empresa in companies]
        con_admin = {fila[0] for fila in db.query(user_model.User.company_id).filter(
            user_model.User.company_id.in_(ids), user_model.User.is_active.is_(True),
            user_model.User.role == "ADMINISTRADOR",
        ).all()}
        return [company_schema.CompanyResponse.model_validate(empresa).model_copy(
            update={"tiene_administrador": empresa.id in con_admin}
        ) for empresa in companies]
    return companies


@router.get("/{company_id}", response_model=company_schema.CompanyResponse,
            dependencies=[Depends(require_permission("company", "read"))])
def read_company(
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
):
    return company_dep


@router.put("/{company_id}", response_model=company_schema.CompanyResponse)
def update_company(
    company_id: int,
    company: company_schema.CompanyUpdate,
    if_match: str | None = Header(None),
    x_motivo: str | None = Header(None),
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("company", "update")),
):
    version = leer_version(if_match)
    if "is_trial" in company.model_fields_set:
        if not (current_user.is_superuser and not current_user.company_id):
            raise HTTPException(403, "Solo la plataforma puede cambiar el período de prueba")
        if company.is_trial is None:
            raise HTTPException(422, "Indique el estado del período de prueba")
    datos = company.model_dump(exclude_unset=True)
    empresa = configuracion.bloquear(db, company_id)
    ejecutar(db, lambda: configuracion.guardar(db, empresa, datos, current_user.id, version, unquote(x_motivo) if x_motivo else None))
    return empresa


# Dian Billing Range endpoints
@router.post(
    "/{company_id}/billing-ranges/",
    response_model=db_schema.DianBillingRangeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_billing_range(
    company_id: int,
    range_data: db_schema.DianBillingRangeCreate,
    operacion=operacion_facturacion,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("company", "create")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if not db_company:
        raise HTTPException(status_code=404, detail="Company not found")

    service = dbr_service.DianBillingRangeService(db)
    result = service.create_range(range_data, company_id)
    db.commit()
    return result


@router.get(
    "/{company_id}/billing-ranges/",
    response_model=List[db_schema.DianBillingRangeResponse],
)
def list_billing_ranges(
    company_id: int,
    active: bool = False,
    operacion=operacion_facturacion,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("company", "read")),
):
    service = dbr_service.DianBillingRangeService(db)
    if active:
        return service.get_active_ranges(company_id)
    return service.get_ranges(company_id)


@router.get("/{company_id}/billing-ranges/next-number/")
def get_next_billing_number(
    company_id: int,
    prefix: str,
    operacion=operacion_facturacion,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("company", "read")),
):
    service = dbr_service.DianBillingRangeService(db)
    next_num = service.get_next_number(company_id, prefix)
    if next_num is None:
        raise HTTPException(
            status_code=404,
            detail="No active billing range found for this prefix",
        )
    return {"next_number": next_num, "prefix": prefix}


@router.post("/{company_id}/billing-ranges/{range_id}/consume/")
def consume_billing_number(
    company_id: int,
    range_id: int,
    operacion=operacion_facturacion,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("company", "update")),
):
    service = dbr_service.DianBillingRangeService(db)
    success = service.consume_number(range_id, company_id)
    if success:
        db.commit()
    if not success:
        raise HTTPException(
            status_code=400,
            detail="Failed to consume number (range exhausted or not found)",
        )
    return {"message": "Number consumed successfully"}
