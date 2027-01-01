import logging
import os

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.api.v1.routers import (
    accounting,
    admin,
    atenciones_historicas,
    auth,
    company,
    dashboard,
    inventory,
    invoicing,
    partners,
    purchases,
    repair,
    treasury,
    users,
    wallet,
)
from app.core.config import settings

# Configure structured logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("app")

app = FastAPI(title="Business Management System", version="0.1.0")

# Rate limiter — uses Redis if RATE_LIMIT_REDIS_URL is set, else in-memory (single-worker only)
_redis_url = os.getenv("RATE_LIMIT_REDIS_URL", "")
_storage_uri = _redis_url if _redis_url else "memory://"
limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"], storage_uri=_storage_uri)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS with allowed origins from settings
origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()]

if not origins:
    env = settings.ENVIRONMENT
    if env == "production":
        raise ValueError(
            "ALLOWED_ORIGINS must be set in production. "
            "Example: ALLOWED_ORIGINS=https://app.example.com,https://admin.example.com"
        )
    elif env == "staging":
        logger.warning(
            "ALLOWED_ORIGINS not set in staging. Using wildcard - NOT recommended."
        )
        origins = ["*"]
    else:
        origins = [
            "http://localhost:8080",
            "http://localhost:8081",
            "http://127.0.0.1:8080",
            "http://127.0.0.1:8081",
        ]
        logger.warning(
            "ALLOWED_ORIGINS not set. Using development defaults: %s", origins
        )

logger.info("CORS allowed origins: %s", origins)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

# Include routers
from app.api.v1.deps import exigir_operacion_empresa
from app.api.v1.routers import configuracion_empresa

app.include_router(configuracion_empresa.router, prefix="/api/v1/companies", tags=["configuración de empresa"])
app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(company.router, prefix="/api/v1/companies", tags=["companies"])
from app.api.v1.routers import accounting_audit

app.include_router(accounting_audit.router, prefix="/api/v1/accounting/audit", tags=["accounting-audit"], dependencies=[Depends(exigir_operacion_empresa('contabilidad'))])
app.include_router(accounting.router, prefix="/api/v1/accounting", tags=["accounting"], dependencies=[Depends(exigir_operacion_empresa('contabilidad'))])
app.include_router(partners.router, prefix="/api/v1/partners", tags=["partners"], dependencies=[Depends(exigir_operacion_empresa(None))])
app.include_router(invoicing.router, prefix="/api/v1/invoicing", tags=["invoicing"], dependencies=[Depends(exigir_operacion_empresa('facturacion_basica'))])
app.include_router(repair.router, prefix="/api/v1/repair", tags=["repair"], dependencies=[Depends(exigir_operacion_empresa('taller'))])
app.include_router(atenciones_historicas.router, prefix="/api/v1/taller-historico", tags=["taller-historico"])
app.include_router(inventory.router, prefix="/api/v1/inventory", tags=["inventory"], dependencies=[Depends(exigir_operacion_empresa('inventario'))])
app.include_router(wallet.router, prefix="/api/v1/wallet", tags=["wallet"], dependencies=[Depends(exigir_operacion_empresa(None))])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["admin"])
app.include_router(treasury.router, prefix="/api/v1/treasury", tags=["treasury"], dependencies=[Depends(exigir_operacion_empresa(None))])
app.include_router(purchases.router, prefix="/api/v1/purchases", tags=["purchases"], dependencies=[Depends(exigir_operacion_empresa('inventario'))])
app.include_router(users.router, prefix="/api/v1/users", tags=["users"])
app.include_router(dashboard.router, prefix="/api/v1/dashboard", tags=["dashboard"], dependencies=[Depends(exigir_operacion_empresa(None))])

# Serve uploaded files

try:
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
except PermissionError:
    logger.error(
        f"Cannot create upload directory '{settings.UPLOAD_DIR}'. "
        f"Ensure the directory exists and is writable by the application user. "
        f"Run: sudo chown -R <uid>:<gid> ./uploads && sudo chmod -R 775 ./uploads"
    )
app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")

# Task Scheduler for Automated Backups
from app.core.scheduler import start_scheduler, stop_scheduler


@app.on_event("startup")
async def startup_event():
    start_scheduler()

@app.on_event("shutdown")
def shutdown_event():
    stop_scheduler()


@app.get("/")
async def root():
    return {"message": "Welcome to the Business Management System API"}


@app.get("/health")
async def health_check():
    """Health check endpoint with DB dependency."""
    from sqlalchemy import text

    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    finally:
        db.close()
    from fastapi.responses import JSONResponse
    status_code = 200 if db_status == "ok" else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": "ok" if status_code == 200 else "degraded", "db": db_status},
    )


# Global exception handlers
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning(f"Validation error: {exc.errors()}")
    errors = []
    for err in exc.errors():
        errors.append(
            {
                "loc": err.get("loc", []),
                "msg": str(err.get("msg", "")),
                "type": err.get("type", ""),
            }
        )
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Validation error",
            "errors": errors,
        },
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    headers = {}
    origin = request.headers.get("origin")
    if origin:
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
        headers=headers,
    )
