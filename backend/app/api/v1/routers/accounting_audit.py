"""API del centro contable con permisos específicos."""

import csv
import io
from datetime import date
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import String, cast
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import require_permission, verify_company_membership
from app.core.database import get_db
from app.models.sql.accounting_audit import (
    AuditAction,
    AuditFinding,
    AuditObservation,
    AuditResult,
    AuditRun,
)
from app.models.sql.fiscal_period import FiscalPeriod
from app.models.sql.audit import Permission
from app.models.sql.user import user_permissions
from app.services import accounting_audit as audit
from app.services.audit_controls import CATALOG
from app.services.audit_worker import process

router = APIRouter(dependencies=[Depends(verify_company_membership)])
MODULE = "accounting_audit"


class RunRequest(BaseModel):
    period_id: int = Field(gt=0)
    cutoff: date
    request_key: str = Field(min_length=1, max_length=120, pattern=r"^\S+$")


class ActionRequest(BaseModel):
    kind: Literal["assign", "comment", "verify", "request_justification", "justify"]
    version: int = Field(gt=0)
    detail: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    assignee: int | None = Field(None, gt=0)
    until: date | None = None


class CloseRequest(BaseModel):
    run_id: int = Field(gt=0)


def transform(call):
    try:
        return call()
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except audit.Conflict as error:
        raise HTTPException(
            409, {"message": str(error), "obstacles": error.obstacles or []}
        ) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


def summary(db, run):
    stale = run.revision is not None and (
        run.revision != audit.revision(db, run.company_id) or run.rules != audit.RULES
    )
    return dict(
        id=run.id,
        period_id=run.period_id,
        cutoff=run.cutoff,
        state=run.state,
        rules=run.rules,
        stale=stale,
        revision=run.revision,
        created_at=run.created_at,
        finished_at=run.finished_at,
        results=[
            dict(
                control=r.control,
                name=CATALOG[r.control],
                state=r.state,
                detail=r.detail,
                tested=r.tested,
            )
            for r in audit.scope(db, AuditResult, run.company_id)
            .filter_by(run_id=run.id)
            .order_by(AuditResult.control)
        ],
    )


def finding(db, row):
    return dict(
        id=row.id,
        control=row.control,
        name=CATALOG[row.control],
        cutoff=row.cutoff,
        period_id=row.period_id,
        state="review" if audit.expired(row) else row.state,
        severity=row.severity,
        version=row.version,
        assignee=row.assignee,
        requested_by=row.requested_by,
        justified_until=row.justified_until,
        **{key: value for key, value in row.evidence.items() if key != "severity"},
    )


@router.get("/periods")
def periods(
    company_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "read")),
):
    from app.services.fiscal_rules import local_day
    from app.models.sql.user import User

    actions = set(
        row.action
        for row in db.query(Permission)
        .join(user_permissions)
        .filter(Permission.module == MODULE, user_permissions.c.user_id == user.id)
    )
    if user.is_superuser and not user.company_id:
        actions = {"read", "run", "manage", "justify", "export", "close"}
    return dict(
        periods=[
            dict(
                id=p.id,
                start=local_day(p.start_date),
                end=local_day(p.end_date),
                closed=p.is_closed,
            )
            for p in audit.scope(db, FiscalPeriod, company_id).order_by(
                FiscalPeriod.start_date.desc()
            )
        ],
        permissions=sorted(actions),
        user=user.id,
        assignees=[
            dict(id=u.id, name=u.full_name or u.username)
            for u in db.query(User)
            .filter_by(company_id=company_id, is_active=True)
            .order_by(User.username)
        ]
        if "manage" in actions
        else [],
    )


@router.post("/runs", status_code=202)
def start(
    data: RunRequest,
    company_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "run")),
):
    row = transform(
        lambda: audit.enqueue(
            db, company_id, data.period_id, data.cutoff, data.request_key, user.id
        )
    )
    rid = row.id
    db.commit()
    background.add_task(process, company_id, rid, sessionmaker(bind=db.get_bind()))
    return {"id": rid}


@router.get("/runs")
def runs(
    company_id: int,
    period_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "read")),
):
    query = (
        audit.scope(db, AuditRun, company_id)
        .filter_by(period_id=period_id)
        .order_by(AuditRun.id.desc())
    )
    return [summary(db, row) for row in query.limit(20)]


@router.get("/runs/{rid}")
def run(
    rid: int,
    company_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "read")),
):
    return summary(db, transform(lambda: audit.get(db, AuditRun, company_id, rid)))


def filters(
    period_id: int,
    cutoff: date | None = None,
    control: str | None = None,
    severity: str | None = None,
    state: str | None = None,
    source: str | None = None,
    document: int | None = None,
    partner: int | None = None,
    account: str | None = None,
    assignee: int | None = None,
    search: str | None = Query(None, max_length=120),
):
    return locals()


def finding_query(db, cid, params):
    query = audit.scope(db, AuditFinding, cid).filter_by(period_id=params["period_id"])
    for field in ("cutoff", "control", "severity", "state", "assignee"):
        if params[field] is not None:
            if field == "state" and params[field] in ("review", "justified"):
                from datetime import datetime, timezone
                from sqlalchemy import and_, or_
                from app.services.fiscal_rules import local_day

                today = local_day(datetime.now(timezone.utc))
                if params[field] == "review":
                    query = query.filter(
                        or_(
                            AuditFinding.state == "review",
                            and_(
                                AuditFinding.state == "justified",
                                AuditFinding.justified_until < today,
                            ),
                        )
                    )
                else:
                    query = query.filter(
                        AuditFinding.state == "justified",
                        AuditFinding.justified_until >= today,
                    )
            else:
                query = query.filter(getattr(AuditFinding, field) == params[field])
    for field in ("source", "document", "partner", "account"):
        if params[field] is not None:
            query = query.filter(
                cast(AuditFinding.evidence[field].as_string(), String)
                == str(params[field])
            )
    if params["search"]:
        query = query.filter(
            cast(AuditFinding.evidence, String).icontains(
                params["search"], autoescape=True
            )
        )
    return query


@router.get("/findings")
def findings(
    company_id: int,
    params=Depends(filters),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "read")),
):
    query = finding_query(db, company_id, params)
    return {
        "total": query.count(),
        "entries": [
            finding(db, r)
            for r in query.order_by(AuditFinding.severity, AuditFinding.id.desc())
            .offset(offset)
            .limit(limit)
        ],
    }


def cell(value):
    value = "" if value is None else str(value)
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(
        ("\t", "\r", "\n")
    ):
        return "'" + value
    return value


@router.get("/findings/export")
def export(
    company_id: int,
    params=Depends(filters),
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "export")),
):
    output = io.StringIO()
    writer = csv.writer(output)
    keys = (
        "cutoff",
        "control",
        "severity",
        "state",
        "source",
        "document",
        "expected",
        "observed",
        "difference",
        "detail",
    )
    writer.writerow(
        [
            "Corte",
            "Control",
            "Severidad",
            "Estado",
            "Módulo",
            "Documento",
            "Esperado",
            "Observado",
            "Diferencia",
            "Detalle",
            "Versión de reglas",
            "Moneda",
        ]
    )
    for row in (
        finding_query(db, company_id, params).order_by(AuditFinding.id).yield_per(200)
    ):
        data = finding(db, row)
        writer.writerow([*(cell(data.get(key)) for key in keys), audit.RULES, "COP"])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=hallazgos-contables.csv"},
    )


@router.get("/findings/{rid}")
def detail(
    rid: int,
    company_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "read")),
):
    row = transform(lambda: audit.get(db, AuditFinding, company_id, rid))
    return {
        **finding(db, row),
        "actions": [
            dict(kind=a.kind, detail=a.detail, user=a.actor_id, date=a.created_at)
            for a in audit.scope(db, AuditAction, company_id)
            .filter_by(finding_id=rid)
            .order_by(AuditAction.id)
        ],
        "observations": [
            dict(run=o.run_id, evidence=o.evidence)
            for o in audit.scope(db, AuditObservation, company_id)
            .filter_by(finding_id=rid)
            .order_by(AuditObservation.id)
        ],
    }


def has_action(db, user, action):
    if user.is_superuser and not user.company_id:
        return True
    return (
        db.query(Permission.id)
        .join(user_permissions)
        .filter(
            Permission.module == MODULE,
            Permission.action == action,
            user_permissions.c.user_id == user.id,
        )
        .first()
        is not None
    )


@router.post("/findings/{rid}/actions")
def act(
    rid: int,
    company_id: int,
    data: ActionRequest,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "read")),
):
    if not has_action(db, user, "justify" if data.kind == "justify" else "manage"):
        raise HTTPException(403, "No tiene permiso para esta acción")
    row = transform(lambda: audit.change(db, company_id, rid, user.id, data))
    response = finding(db, row)
    db.commit()
    return response


@router.post("/periods/{pid}/simulate")
def simulate(
    pid: int,
    company_id: int,
    data: CloseRequest,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "close")),
):
    return transform(
        lambda: audit.close(db, company_id, pid, data.run_id, user.id, simulate=True)
    )


@router.post("/periods/{pid}/close")
def close(
    pid: int,
    company_id: int,
    data: CloseRequest,
    db: Session = Depends(get_db),
    user=Depends(require_permission(MODULE, "close")),
):
    result = transform(lambda: audit.close(db, company_id, pid, data.run_id, user.id))
    db.commit()
    return result
