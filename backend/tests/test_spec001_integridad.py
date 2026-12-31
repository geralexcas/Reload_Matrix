from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError
from app.core.tenant_context import current_tenant_id
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.accounting_events import (
    AccountingEvent,
    AccountingRevision,
    EventLine,
    PaymentApplication,
    FiscalPolicy,
)
from app.models.sql.fiscal_period import FiscalPeriod
from app.services.accounting_integrity import (
    require_period,
    utc_instant,
    validate_lines,
    validate_totals,
    money,
)
from app.services.accounting_service import AccountingService
from app.services.accounting_diagnostic import diagnostico


def evento(cid, key):
    return AccountingEvent(
        company_id=cid,
        kind="venta",
        source="invoice",
        document_id=1,
        request_key=key,
        fingerprint="a" * 64,
        effective_date=date.today(),
    )


def test_vinculos(db_session, test_company, chart_of_accounts, test_company_b):
    db = db_session
    cid = test_company.id
    a, b, c = [evento(cid, k) for k in "abc"]
    db.add_all([a, b, c])
    db.flush()
    line = EventLine(
        company_id=cid,
        event_id=a.id,
        source_line=1,
        amount=100,
        reversed_amount=40,
        unit_cost=60,
    )
    db.add(line)
    db.flush()
    cuenta = AccountingService(db)._get_account_by_code(cid, "111001")
    for pago, valor in [(b, 40), (c, 60)]:
        db.add(
            PaymentApplication(
                company_id=cid,
                event_id=pago.id,
                line_id=line.id,
                method="CASH",
                account_id=cuenta.id,
                amount=valor,
            )
        )
    db.commit()
    assert sum(p.amount for p in db.query(PaymentApplication)) == 100
    assert line.reversible == 60
    line.reversed_amount = 101
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
    db.add(evento(cid, "a"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
    token = current_tenant_id.set(test_company_b.id)
    try:
        assert not db.query(AccountingEvent).all()
        assert db.query(AccountingEvent).count() == 0
        assert db.query(PaymentApplication).count() == 0
    finally:
        current_tenant_id.reset(token)


def test_fechas(db_session, test_company):
    cid = test_company.id
    inicio = utc_instant(date(2026, 1, 1))
    assert inicio == datetime(2026, 1, 1, 5, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="período"):
        require_period(db_session, cid, inicio)
    for i in range(2):
        db_session.add(
            FiscalPeriod(
                company_id=cid, start_date=inicio, end_date=inicio + timedelta(days=1)
            )
        )
        db_session.commit()
        if i == 0:
            assert require_period(db_session, cid, inicio)
            with pytest.raises(ValueError, match="período"):
                require_period(db_session, cid, inicio - timedelta(seconds=1))
    with pytest.raises(ValueError, match="período"):
        require_period(db_session, cid, inicio)


@pytest.mark.parametrize(
    "operation", ["manual", "apertura", "reversión", "nota", "compra", "venta"]
)
def test_bloqueo(db_session, test_company, chart_of_accounts, operation):
    from app.models.sql.credit_debit_notes import CreditDebitNote

    cid = test_company.id
    service = AccountingService(db_session)
    original = service.create_opening_entry(
        cid, Decimal(100), Decimal(100), commit=True
    )
    version = db_session.query(AccountingRevision).one().version
    period = db_session.query(FiscalPeriod).one()
    db_session.info['audit_closing_period'] = (cid, period.id)
    period.is_closed = True
    db_session.commit()
    assert db_session.query(AccountingRevision).one().version > version
    with pytest.raises(ValueError, match="período|closed"):
        if operation == "manual":
            db_session.add(
                JournalEntry(company_id=cid, entry_date=datetime.now(timezone.utc))
            )
        elif operation == "nota":
            db_session.add(
                CreditDebitNote(
                    company_id=cid,
                    original_invoice_id=1,
                    note_number="NC1",
                    note_type="CREDIT",
                    amount=1,
                    reason="prueba",
                )
            )
        elif operation == "apertura":
            service.create_opening_entry(cid, Decimal(100), Decimal(100))
        elif operation == "reversión":
            service.reverse_journal_entry(original.id, cid)
        elif operation == "compra":
            service.create_journal_entry_from_purchase(
                1, cid, Decimal(100), Decimal(100), Decimal(0), 1, "CREDIT"
            )
        else:
            service.create_journal_entry_from_invoice(
                1, cid, Decimal(100), Decimal(100), Decimal(0), 1
            )
        db_session.flush()
    db_session.rollback()
    assert db_session.query(JournalEntry).count() == 1


def test_politica(db_session, test_company, test_user):
    cid = test_company.id

    def regla(day):
        return FiscalPolicy(
            company_id=cid,
            concept="UVT",
            starts=day,
            source="prueba",
            parameters={"valor": 52374},
            approved_by=test_user.id,
        )

    db_session.add(regla(date(2026, 1, 1)))
    db_session.commit()
    assert diagnostico(db_session, cid)["politicas"][0]["concepto"] == "UVT"
    db_session.add(regla(date(2026, 2, 1)))
    with pytest.raises(ValueError, match="superpuestas"):
        db_session.flush()
    db_session.rollback()


def test_importes(db_session, test_company, chart_of_accounts):
    assert money("1.005") == Decimal("1.01")
    for total, currency in [(2, "USD"), (3, "COP")]:
        with pytest.raises(ValueError):
            validate_totals([1, 1], total, currency)
    cid = test_company.id
    cuenta = AccountingService(db_session)._get_account_by_code(cid, "111001")

    def linea(d, c):
        return SimpleNamespace(account_id=cuenta.id, debit_amount=d, credit_amount=c)

    for d, c in [(0, 0), (1, 1), (-1, 0), (1.005, 0), (2, 0)]:
        with pytest.raises(ValueError):
            validate_lines(db_session, cid, [linea(d, c), linea(0, 1)])
    cuenta.is_active = False
    db_session.flush()
    with pytest.raises(ValueError, match="Cuenta"):
        validate_lines(db_session, cid, [linea(1, 0), linea(0, 1)])


@pytest.mark.parametrize("fase", ["previo", "flush", "commit_interno"])
def test_atomicidad(db_session, test_company, chart_of_accounts, fase):
    from app.services.accounting_operation import execute_operation
    from app.models.sql.accounting.cash_account import CashAccount

    cid = test_company.id

    def action():
        db_session.add(CashAccount(company_id=cid, name="No persistir"))
        if fase == "flush":
            db_session.flush()
        if fase == "commit_interno":
            db_session.commit()
        raise RuntimeError("fallo simulado")

    with pytest.raises((RuntimeError, ValueError), match="fallo simulado|interna"):
        execute_operation(db_session, cid, None, "test", "A", {}, action)
    assert not db_session.query(CashAccount).count()
    assert not db_session.query(AccountingEvent).count()


def test_reintento_y_envio(db_session, test_company, chart_of_accounts):
    from sqlalchemy.orm import sessionmaker
    from app.services.accounting_operation import (
        execute_operation,
        OperationConflict,
        deliver_pending,
    )
    from app.models.sql.accounting_events import PendingDispatch

    cid = test_company.id
    llamadas = []

    def action():
        llamadas.append(1)
        return 10, {"id": 10}, {"prueba": {"id": 10}}

    def run(data):
        return execute_operation(db_session, cid, None, "test", "A", data, action)

    assert run({"valor": 1}) == run({"valor": 1}) == {"id": 10}
    with pytest.raises(OperationConflict):
        run({"valor": 2})
    assert llamadas == [1]
    job = db_session.query(PendingDispatch).one().id
    factory = sessionmaker(bind=db_session.get_bind())

    def error(*args):
        raise ConnectionError("sin respuesta")

    with pytest.raises(ConnectionError):
        deliver_pending(factory, cid, job, error)
    delivered = []

    def send(*args):
        delivered.append(args)

    assert deliver_pending(factory, cid, job, send)
    assert not deliver_pending(factory, cid, job, send)
    assert delivered == [("prueba", {"id": 10}, f"{cid}:{job}")]
    db_session.expire_all()
    assert db_session.query(PendingDispatch).one().attempts == 2


def test_no_redondear_en_bd(db_session, test_company, chart_of_accounts):
    from app.models.sql.accounting.journal_entry_line import JournalEntryLine

    cid = test_company.id
    account = AccountingService(db_session)._get_account_by_code(cid, "111001")
    entry = JournalEntry(company_id=cid)
    db_session.add(entry)
    db_session.flush()
    db_session.add(
        JournalEntryLine(
            journal_entry_id=entry.id,
            account_id=account.id,
            debit_amount=Decimal("1.005"),
            credit_amount=0,
        )
    )
    with pytest.raises(ValueError, match="decimales"):
        db_session.flush()
    db_session.rollback()
