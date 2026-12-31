"""Despacho manual, recuperación de cola y agenda diaria."""

from datetime import datetime, timezone, timedelta
import logging
from app.core.database import SessionLocal
from app.core.tenant_context import current_tenant_id
from app.models.sql.accounting_audit import AuditRun
from app.models.sql.company import Company
from app.models.sql.fiscal_period import FiscalPeriod
from app.services import accounting_audit as audit
from app.services.accounting_integrity import lock_company, utc_instant
from app.services.fiscal_rules import local_day
from sqlalchemy import or_

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=15)


def process(cid, rid, factory=None):
    token = current_tenant_id.set(cid)
    try:
        factory = factory or SessionLocal
        with factory.begin() as db:
            lock_company(db, cid)
            job = audit.get(db, AuditRun, cid, rid)
            now = datetime.now(timezone.utc)
            if job.state not in ("queued", "running"):
                return
            if (
                job.state == "running"
                and job.started_at
                and utc_instant(job.started_at) > now - LEASE
            ):
                return
            job.state = "running"
            job.started_at = now
        with factory.begin() as db:
            audit.execute(db, cid, rid)
    except Exception:
        log.exception("Error procesando auditoría %s de empresa %s", rid, cid)
    finally:
        current_tenant_id.reset(token)


def scan(daily=False, factory=None):
    factory = factory or SessionLocal
    with factory() as db:
        companies = [row.id for row in db.query(Company.id).filter_by(is_active=True)]
    cutoff = local_day(datetime.now(timezone.utc)) - timedelta(days=1)
    for cid in companies:
        token = current_tenant_id.set(cid)
        try:
            if daily:
                with factory.begin() as db:
                    instant = utc_instant(cutoff)
                    periods = (
                        audit.scope(db, FiscalPeriod, cid)
                        .filter(
                            FiscalPeriod.start_date <= instant,
                            FiscalPeriod.end_date >= instant,
                            FiscalPeriod.is_closed.is_(False),
                        )
                        .all()
                    )
                    if len(periods) == 1:
                        audit.enqueue(
                            db,
                            cid,
                            periods[0].id,
                            cutoff,
                            f"daily:{cutoff}:{audit.RULES}",
                        )
            with factory() as db:
                ids = [
                    row.id
                    for row in audit.scope(db, AuditRun, cid)
                    .filter(
                        or_(
                            AuditRun.state == "queued",
                            (AuditRun.state == "running")
                            & (
                                AuditRun.started_at
                                <= datetime.now(timezone.utc) - LEASE
                            ),
                        )
                    )
                    .order_by(AuditRun.id)
                ]
            for rid in ids:
                process(cid, rid, factory)
        except (audit.Conflict, ValueError):
            log.info("Auditoría diaria pendiente para la empresa %s", cid)
        except Exception:
            log.exception("Error en cola de auditoría de la empresa %s", cid)
        finally:
            current_tenant_id.reset(token)
