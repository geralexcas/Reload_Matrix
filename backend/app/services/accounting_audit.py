"""Ejecuciones, hallazgos y cierre fiscal."""

from datetime import datetime, timezone
import json
import logging
from app.models.sql.accounting_audit import (
    AuditRun,
    AuditResult,
    AuditFinding,
    AuditObservation,
    AuditAction,
    AuditCloseEvidence,
)
from app.models.sql.accounting_events import (
    AccountingRevision,
    FiscalPolicy,
    PeriodClosure,
)
from app.models.sql.audit import AuditLog
from app.models.sql.fiscal_period import FiscalPeriod
from app.models.sql.user import User
from app.services.accounting_integrity import lock_company
from app.services.audit_controls import CONTROLS, CATALOG, Context, Evidence
from app.services.fiscal_rules import local_day

RULES = "2"
logger = logging.getLogger(__name__)


class Conflict(ValueError):
    def __init__(self, message, obstacles=None):
        super().__init__(message)
        self.obstacles = obstacles


def scope(db, model, cid):
    return db.query(model).filter_by(company_id=cid)


def get(db, model, cid, rid):
    value = scope(db, model, cid).filter_by(id=rid).populate_existing().one_or_none()
    if value is None:
        raise LookupError("Recurso inexistente")
    return value


def revision(db, cid):
    item = scope(db, AccountingRevision, cid).populate_existing().one_or_none()
    return item.version if item else 0


def expired(row, today=None):
    return row.state == "justified" and (
        not row.justified_until
        or row.justified_until < (today or local_day(datetime.now(timezone.utc)))
    )


def enqueue(db, cid, period_id, cutoff, key, actor=None):
    lock_company(db, cid)
    period = get(db, FiscalPeriod, cid, period_id)
    if not local_day(period.start_date) <= cutoff <= local_day(period.end_date):
        raise ValueError("Corte fuera del período")
    existing = scope(db, AuditRun, cid).filter_by(request_key=key).first()
    if existing:
        if (existing.period_id, existing.cutoff, existing.actor_id) != (
            period_id,
            cutoff,
            actor,
        ):
            raise Conflict("Clave de ejecución usada con otros parámetros")
        return existing
    active = (
        scope(db, AuditRun, cid)
        .filter_by(period_id=period_id, cutoff=cutoff)
        .filter(AuditRun.state.in_(("queued", "running")))
        .first()
    )
    if active:
        # Registrar todas las claves válidas mediante ejecuciones independientes.
        # Solo el trabajador escribe efectos y serializa por empresa.
        raise Conflict("Ya hay una ejecución pendiente para este corte")
    run = AuditRun(
        company_id=cid,
        period_id=period_id,
        cutoff=cutoff,
        request_key=key,
        rules=RULES,
        actor_id=actor,
    )
    db.add(run)
    db.flush()
    return run


def audit_action(db, finding, actor, kind, message, before=None):
    after = dict(
        state=finding.state,
        version=finding.version,
        assigned=finding.assignee,
        reason=message,
    )
    log = AuditLog(
        company_id=finding.company_id,
        user_id=actor,
        action="UPDATE",
        entity_type="AccountingAuditFinding",
        entity_id=finding.id,
        old_values=json.dumps(before),
        new_values=json.dumps(after, ensure_ascii=False),
    )
    db.add(log)
    db.flush()
    db.add(
        AuditAction(
            company_id=finding.company_id,
            finding_id=finding.id,
            actor_id=actor,
            kind=kind,
            detail=message,
            log_id=log.id,
        )
    )


def record(db, run, control, evidence):
    candidates = (
        scope(db, AuditFinding, run.company_id)
        .filter_by(period_id=run.period_id, cutoff=run.cutoff, control=control)
        .all()
    )
    known = {f.dimension: f for f in candidates}
    for key, item in evidence.items.items():
        row = known.get(key)
        if row is None:
            row = AuditFinding(
                company_id=run.company_id,
                period_id=run.period_id,
                cutoff=run.cutoff,
                control=control,
                dimension=key,
                severity=item["severity"],
                evidence=item,
                state="open",
                version=1,
            )
            db.add(row)
            db.flush()
        else:
            row.evidence = item
            row.severity = item["severity"]
            row.version += 1
            if (
                row.state == "resolved"
                or expired(row)
                or (row.state == "justified" and row.severity == "critical")
            ):
                old = row.state
                row.state = "open"
                row.justified_until = None
                audit_action(
                    db,
                    row,
                    None,
                    "reopen",
                    "La diferencia reapareció o requiere revisión",
                    old,
                )
        db.add(
            AuditObservation(
                company_id=run.company_id,
                run_id=run.id,
                finding_id=row.id,
                evidence=item,
            )
        )
    if not evidence.missing:
        for row in candidates:
            if row.dimension not in evidence.items and row.state != "resolved":
                old = row.state
                row.state = "resolved"
                row.version += 1
                db.add(
                    AuditObservation(
                        company_id=run.company_id,
                        run_id=run.id,
                        finding_id=row.id,
                        evidence={
                            "detail": "La última comprobación no encontró la diferencia",
                            "resolved": True,
                        },
                    )
                )
                audit_action(
                    db, row, None, "resolve", "Verificado por nueva ejecución", old
                )


def execute(db, cid, rid):
    # La transacción única mantiene el bloqueo que comparten las escrituras contables.
    # Al caer el proceso, PostgreSQL revierte los efectos y conserva la ejecución en cola.
    lock_company(db, cid)
    run = get(db, AuditRun, cid, rid)
    if run.state not in ("queued", "running"):
        return run
    period = get(db, FiscalPeriod, cid, run.period_id)
    run.state = "running"
    run.started_at = datetime.now(timezone.utc)
    run.revision = revision(db, cid)
    run.rules = RULES
    run.metadata_snapshot = {
        "sources": list(CATALOG),
        "from": local_day(period.start_date).isoformat(),
        "policies": [p.id for p in scope(db, FiscalPolicy, cid)],
        "tolerance": "0.00",
    }
    ctx = Context(db, cid, period, run.cutoff)
    failures = 0
    for control, calculate in CONTROLS.items():
        evidence = Evidence()
        try:
            with db.begin_nested():
                calculate(ctx, evidence)
                record(db, run, control, evidence)
                db.flush()
        except Exception:
            logger.exception("Fallo de auditoría %s en ejecución %s", control, rid)
            failures += 1
            db.add(
                AuditResult(
                    company_id=cid,
                    run_id=rid,
                    control=control,
                    state="failed",
                    detail="Error al consultar este control. Reintente la ejecución.",
                    tested=0,
                )
            )
            continue
        if evidence.not_applicable:
            state, detail = "not_applicable", evidence.not_applicable
        elif evidence.missing:
            state, detail = "incomplete", "Falta evidencia obligatoria"
        elif any(i["severity"] == "critical" for i in evidence.items.values()):
            state, detail = "critical", "Diferencias críticas"
        elif evidence.items:
            state, detail = "warning", "Advertencias para revisión"
        elif not evidence.tested:
            state, detail = "no_data", "Sin operaciones para comparar"
        else:
            state, detail = "ok", "Sin diferencias en las comparaciones ejecutadas"
        db.add(
            AuditResult(
                company_id=cid,
                run_id=rid,
                control=control,
                state=state,
                detail=detail,
                tested=evidence.tested,
            )
        )
    run.state = (
        "failed"
        if failures == len(CONTROLS)
        else ("partial" if failures else "complete")
    )
    run.finished_at = datetime.now(timezone.utc)
    db.flush()
    return run


def change(db, cid, rid, actor, action):
    lock_company(db, cid)
    row = get(db, AuditFinding, cid, rid)
    if row.version != action.version:
        raise Conflict("El hallazgo cambió. Actualice la consulta")
    if row.state == "resolved":
        raise Conflict("El hallazgo ya está resuelto")
    before = dict(state=row.state, version=row.version, assigned=row.assignee)
    if action.kind == "assign":
        target = (
            db.query(User.id)
            .filter_by(id=action.assignee, company_id=cid, is_active=True)
            .first()
        )
        if not target:
            raise ValueError("Responsable inactivo o fuera de la empresa")
        row.assignee = action.assignee
        row.state = "review"
    elif action.kind == "verify":
        row.state = "pending"
    elif action.kind == "request_justification":
        if row.severity == "critical":
            raise Conflict("Un hallazgo crítico no admite dispensa")
        row.requested_by = actor
        row.state = "review"
    elif action.kind == "justify":
        if (
            row.severity == "critical"
            or not row.requested_by
            or row.requested_by == actor
        ):
            raise Conflict(
                "La advertencia requiere un aprobador distinto del solicitante"
            )
        if not action.until or action.until < local_day(datetime.now(timezone.utc)):
            raise ValueError("Vencimiento inválido")
        row.justified_until = action.until
        row.state = "justified"
    row.version += 1
    audit_action(db, row, actor, action.kind, action.detail, before)
    db.flush()
    return row


def close_check(db, cid, period, run):
    obstacles = []
    today = local_day(datetime.now(timezone.utc))
    if period.is_closed:
        obstacles.append(dict(detail="El período ya está cerrado"))
    if today < local_day(period.end_date):
        obstacles.append(dict(detail="El período todavía no termina"))
    if run.period_id != period.id or run.cutoff != local_day(period.end_date):
        obstacles.append(
            dict(detail="La ejecución debe cubrir el último día del período")
        )
    if (
        run.state != "complete"
        or run.revision != revision(db, cid)
        or run.rules != RULES
    ):
        obstacles.append(dict(detail="Se requiere una ejecución completa y vigente"))
    results = {
        x.control: x for x in scope(db, AuditResult, cid).filter_by(run_id=run.id)
    }
    for code in CATALOG:
        result = results.get(code)
        if not result or result.state in ("incomplete", "failed", "no_data"):
            if result and result.state == "no_data" and code in ("C03", "C04", "C07"):
                continue
            obstacles.append(
                dict(control=code, detail="Cobertura obligatoria pendiente")
            )
    for row in scope(db, AuditFinding, cid).filter_by(period_id=period.id):
        if row.state == "resolved" or row.state == "justified" and not expired(row):
            continue
        if row.severity == "critical":
            obstacles.append(
                dict(control=row.control, finding=row.id, detail=row.evidence["detail"])
            )
    return obstacles


def close(db, cid, period_id, rid, actor, simulate=False):
    lock_company(db, cid)
    period = (
        scope(db, FiscalPeriod, cid)
        .filter_by(id=period_id)
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if period is None:
        raise LookupError("Período inexistente")
    run = get(db, AuditRun, cid, rid)
    obstacles = close_check(db, cid, period, run)
    if simulate:
        return {"eligible": not obstacles, "obstacles": obstacles}
    if obstacles:
        raise Conflict("El período no se puede cerrar", obstacles)
    closure = PeriodClosure(
        company_id=cid, period_id=period_id, version=run.revision, closed_by=actor
    )
    db.add(closure)
    db.flush()
    db.add(AuditCloseEvidence(company_id=cid, closure_id=closure.id, run_id=rid))
    db.add(
        AuditLog(
            company_id=cid,
            user_id=actor,
            action="UPDATE",
            entity_type="FiscalPeriod",
            entity_id=period_id,
            old_values='{"closed":false}',
            new_values=json.dumps({"closed": True, "run": rid}),
        )
    )
    db.info["audit_closing_period"] = (cid, period.id)
    try:
        period.is_closed = True
        db.flush()
    finally:
        db.info.pop("audit_closing_period", None)
    return {"eligible": True, "obstacles": [], "closure_id": closure.id}
