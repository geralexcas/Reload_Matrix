"""Usar únicamente con una base desechable migrada hasta M2 y rol de pruebas restringido."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.database import url_para_sqlalchemy
from app.core.tenant_context import current_tenant_id
from app.models.sql.accounting_events import AccountingRevision

pytestmark = pytest.mark.skipif(
    not os.getenv("SPEC001_PG_URL"),
    reason="Se requiere PostgreSQL migrado con rol restringido",
)


@pytest.fixture
def pg():
    engine = create_engine(url_para_sqlalchemy(os.environ["SPEC001_PG_URL"]))
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT current_database()")) == "rm_spec001_test"
        assert not conn.scalar(
            text(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
            )
        )
    yield engine
    engine.dispose()


def test_aislamiento(pg):
    with Session(pg) as db:
        token = current_tenant_id.set(1)
        try:
            for table in (
                "accounting_events",
                "accounting_event_lines",
                "accounting_applications",
                "accounting_dispatches",
                "accounting_policies",
                "accounting_revisions",
                "accounting_closures",
            ):
                assert db.scalar(
                    text(
                        "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname=:name"
                    ),
                    {"name": table},
                )
            assert db.scalars(
                text("SELECT company_id FROM accounting_revisions")
            ).all() == [1]
            assert db.query(AccountingRevision).one().company_id == 1
            with pytest.raises(DBAPIError) as error:
                db.execute(
                    text(
                        "INSERT INTO accounting_revisions(company_id,version) VALUES(2,1)"
                    )
                )
            assert error.value.orig.pgcode == "42501"
            db.rollback()
            with pytest.raises(DBAPIError) as error:
                db.execute(
                    text(
                        "INSERT INTO accounting_event_lines(company_id,event_id,source_line,amount,reversed_amount) VALUES(1,2,1,1,0)"
                    )
                )
            assert error.value.orig.pgcode == "23503"
            db.rollback()
            current_tenant_id.set(2)
            assert db.query(AccountingRevision).one().company_id == 2
        finally:
            current_tenant_id.reset(token)


def test_reintentos_concurrentes(pg):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4
    from threading import Barrier
    from app.services.accounting_operation import execute_operation
    from app.models.sql.accounting_events import AccountingEvent

    key = uuid4().hex
    barrier = Barrier(2)

    def run(n):
        token = current_tenant_id.set(1)
        try:
            with Session(pg) as db:
                barrier.wait(timeout=10)
                return execute_operation(
                    db,
                    1,
                    None,
                    "prueba",
                    key,
                    {"importe": 10},
                    lambda: (1, {"n": n}, {}),
                )
        finally:
            current_tenant_id.reset(token)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(run, [1, 2])
    assert first == second
    token = current_tenant_id.set(1)
    try:
        with Session(pg) as db:
            assert db.query(AccountingEvent).filter_by(request_key=key).count() == 1
    finally:
        current_tenant_id.reset(token)


def test_pa10_cobros_anulacion_y_reversion(pg):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone
    from decimal import Decimal
    from threading import Barrier
    from uuid import uuid4
    from app.models.sql.accounting.cash_account import CashAccount
    from app.models.sql.accounting.journal_entry import JournalEntry
    from app.models.sql.accounting.treasury_transaction import TreasuryTransaction
    from app.models.sql.inventory import Product
    from app.models.sql.partners import Partner
    from app.schemas.invoicing import InvoiceWithItemsCreate
    from app.services.accounting_service import AccountingService
    from app.services.invoicing_service import InvoicingService

    token = current_tenant_id.set(1)
    try:
        with Session(pg) as db:
            service = AccountingService(db)
            service.create_default_chart_of_accounts(1)
            key = uuid4().hex
            partner = Partner(
                company_id=1,
                name=key,
                partner_type="CUSTOMER",
                nit=str(int(key[:7], 16)),
                dv="1",
                responsibility_fiscal="RESPONSABLE IVA",
            )
            product = Product(
                company_id=1,
                name=key,
                sku=key,
                purchase_price=60,
                sale_price=100,
                stock_level=10,
            )
            cash = CashAccount(
                company_id=1,
                name=key,
                current_balance=500,
                linked_account_id=service._get_account_by_code(1, "111001").id,
            )
            db.add_all([partner, product, cash])
            db.flush()
            cid, pid = cash.id, product.id
            data = InvoiceWithItemsCreate(
                invoice_number=key,
                invoice_type="SALE",
                status="ISSUED",
                partner_id=partner.id,
                issue_date=datetime.now(timezone.utc),
                total_amount=100,
                items=[
                    dict(
                        description=key,
                        product_id=pid,
                        quantity=1,
                        unit_price=100,
                        line_total=100,
                    )
                ],
            )
            f = InvoicingService(db).create_invoice_with_items(data, 1)
            fid = f.id

        def race(mode):
            barrier = Barrier(2)

            def run(_):
                local = current_tenant_id.set(1)
                try:
                    with Session(pg) as db:
                        v = InvoicingService(db)
                        barrier.wait(timeout=10)
                        try:
                            if mode == "pay":
                                return v.pay_invoice(fid, 1, "CASH", cid).status
                            return v.cancel_invoice(fid, 1).status
                        except ValueError:
                            return "RECHAZADO"
                finally:
                    current_tenant_id.reset(local)

            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(run, range(2)))

        assert race("pay") == ["PAID", "RECHAZADO"]
        assert race("cancel") == ["CANCELLED", "CANCELLED"]
        with Session(pg) as db:
            assert (
                db.query(TreasuryTransaction)
                .filter_by(company_id=1, cash_account_id=cid)
                .count()
                == 2
            )
            assert db.get(Product, pid).stock_level == 10
            assert db.get(CashAccount, cid).current_balance == 500
        from app.services import sales
        from unittest.mock import patch

        for point in ("move", "post", "collect"):
            with Session(pg) as db:
                from app.models.sql.invoicing import Invoice

                baseline = db.query(JournalEntry).count()
                inv_count = db.query(Invoice).count()
                failed = data.model_copy(
                    update={
                        "invoice_number": uuid4().hex,
                        "is_paid": True,
                        "payment_account_id": cid,
                    }
                )
                real = getattr(sales, point)

                def fail(*args, **kwargs):
                    real(*args, **kwargs)
                    db.flush()
                    raise ValueError("fallo tras el efecto")

                with (
                    patch.object(sales, point, fail),
                    pytest.raises(ValueError, match="fallo tras"),
                ):
                    InvoicingService(db).create_invoice_with_items(failed, 1)
                assert db.query(Invoice).count() == inv_count
                assert db.query(JournalEntry).count() == baseline
                assert db.get(Product, pid).stock_level == 10
                assert db.get(CashAccount, cid).current_balance == 500
    finally:
        current_tenant_id.reset(token)


def test_audit_rls_and_close_race(pg, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date, datetime, timedelta, timezone
    from threading import Barrier
    from uuid import uuid4
    from app.models.sql.accounting_audit import AuditRun
    from app.models.sql.fiscal_period import FiscalPeriod
    from app.models.sql.user import User
    from app.services import accounting_audit as audit
    from app.services.document_ledger import post
    from app.services.accounting_integrity import utc_instant
    from app.services.accounting_service import AccountingService

    for code in audit.CATALOG:
        monkeypatch.setitem(
            audit.CONTROLS, code, lambda ctx, e: e.check("sample", 0, 0, "Prueba")
        )
    key = uuid4().hex
    day = date.today() - timedelta(days=720)
    start = utc_instant(day)
    token = current_tenant_id.set(1)
    try:
        with Session(pg) as db:
            AccountingService(db).create_default_chart_of_accounts(1)
            actor = User(
                email=f"{key}@example.com",
                username=key,
                hashed_password="fixture",
                company_id=1,
            )
            period = FiscalPeriod(
                company_id=1,
                start_date=start,
                end_date=start + timedelta(hours=23),
                is_closed=False,
            )
            db.add_all([actor, period])
            db.commit()
            pid, aid = period.id, actor.id
            queued = audit.enqueue(db, 1, pid, day, key, aid)
            rid = queued.id
            db.commit()
        current_tenant_id.set(2)
        with Session(pg) as db:
            assert db.query(AuditRun).filter_by(id=rid).first() is None
            assert (
                db.scalar(
                    text("SELECT count(*) FROM accounting_audit_runs WHERE id=:id"),
                    {"id": rid},
                )
                == 0
            )
        current_tenant_id.set(1)

        def race(fn):
            gate = Barrier(2)

            def invoke(other):
                tenant = current_tenant_id.set(1)
                try:
                    with Session(pg) as db:
                        gate.wait(timeout=10)
                        try:
                            result = fn(db, other)
                            db.commit()
                            return result
                        except ValueError:
                            db.rollback()
                            return False
                finally:
                    current_tenant_id.reset(tenant)

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(invoke, (False, True)))

        assert race(lambda db, _: audit.execute(db, 1, rid).state) == [
            "complete",
            "complete",
        ]

        def contend(db, writer):
            if writer:
                post(
                    db,
                    1,
                    key,
                    [("111001", 1), ("3100", -1)],
                    start + timedelta(hours=1),
                )
                return True
            return bool(audit.close(db, 1, pid, rid, aid)["closure_id"])

        assert sum(race(contend)) == 1
    finally:
        current_tenant_id.reset(token)
