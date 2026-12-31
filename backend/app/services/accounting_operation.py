"""Unidad de trabajo para peticiones financieras. No llamar commit desde el callback."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

from app.models.sql.accounting_events import AccountingEvent, PendingDispatch
from app.services.accounting_integrity import (
    BOGOTA,
    lock_company,
    require_period,
    utc_instant,
)


class OperationConflict(ValueError):
    pass


def execute_operation(db, cid, actor, kind, key, payload, action, when=None):
    """El bloqueo por empresa protege también la primera reserva de una clave."""
    now = datetime.now(UTC)
    when = when or now
    request_key = key if key is not None else str(uuid4())
    raw = json.dumps(
        [actor, payload],
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    fingerprint = hashlib.sha256(raw.encode()).hexdigest()
    try:
        if not request_key.strip() or len(request_key) > 120:
            raise ValueError("Clave de operación inválida")
        lock_company(db, cid)
        previous = (
            db.query(AccountingEvent)
            .filter_by(company_id=cid, kind=kind, request_key=request_key)
            .one_or_none()
        )
        if previous:
            if previous.fingerprint != fingerprint:
                raise OperationConflict(
                    "Clave de operación utilizada con datos diferentes"
                )
            result = previous.result
        else:
            require_period(db, cid, when)
            db.info["accounting_operation"] = True
            try:
                document_id, result, dispatches = action()
                db.flush()
            finally:
                db.info.pop("accounting_operation", None)
            entry = AccountingEvent(
                company_id=cid,
                kind=kind,
                request_key=request_key,
                fingerprint=fingerprint,
                source=kind.split(".")[0],
                document_id=document_id,
                effective_date=utc_instant(when).astimezone(BOGOTA).date(),
                actor_id=actor,
                result=result,
            )
            db.add(entry)
            db.flush()
            for destination, data in dispatches.items():
                db.add(
                    PendingDispatch(
                        company_id=cid,
                        event_id=entry.id,
                        destination=destination,
                        payload=data,
                    )
                )
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def deliver_pending(session_factory, cid, dispatch_id, send):
    """El receptor debe deduplicar por la clave estable incluso tras un corte de red."""
    with session_factory.begin() as db:
        job = (
            db.query(PendingDispatch)
            .filter_by(company_id=cid, id=dispatch_id, sent=False)
            .with_for_update()
            .one_or_none()
        )
        if job is None:
            return False
        job.attempts += 1
        try:
            send(job.destination, job.payload, f"{cid}:{job.id}")
        except OSError as error:
            failure = error
        else:
            job.sent = True
            return True
    raise failure
