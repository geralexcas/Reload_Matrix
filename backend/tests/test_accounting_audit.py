from app.models.sql.accounting_audit import AuditRun
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.models.sql.accounting_audit import AuditFinding, AuditObservation, AuditResult
from app.models.sql.fiscal_period import FiscalPeriod
from app.services import accounting_audit as audit
from app.services.audit_controls import CATALOG, CONTROLS


def period(db, cid):
    day = date.today() - timedelta(days=2)
    result = FiscalPeriod(
        company_id=cid,
        start_date=datetime.combine(
            day - timedelta(days=3), datetime.min.time(), timezone.utc
        ),
        end_date=datetime.combine(day, datetime.max.time(), timezone.utc),
        is_closed=False,
    )
    db.add(result)
    db.commit()
    return result


def run(db, cid, period, key):
    row = audit.enqueue(db, cid, period.id, audit.local_day(period.end_date), key)
    audit.execute(db, cid, row.id)
    db.commit()
    return row


def comparison(expected, observed):
    def sample(ctx, e):
        e.check("first", expected, observed, "Prueba", source="invoice", document=100)
        e.check("second", observed, expected, "Otra prueba")

    return sample


def all_ok(monkeypatch):
    for code in CATALOG:
        monkeypatch.setitem(CONTROLS, code, comparison(100, 100))


def test_real_controls_and_coverage(db_session, test_company, chart_of_accounts):
    db = db_session
    cid = test_company.id
    current = db.query(FiscalPeriod).one()
    row = audit.enqueue(db, cid, current.id, date.today(), "real")
    audit.execute(db, cid, row.id)
    db.commit()
    assert row.state == "complete"
    results = {
        r.control: r.state for r in db.query(AuditResult).filter_by(run_id=row.id)
    }
    assert set(results) == set(CATALOG)
    assert results["C08"] == "ok"
    assert results["C10"] == "not_applicable"
    assert results["C03"] == "no_data"


@pytest.mark.parametrize("code", CATALOG)
def test_control_history(db_session, test_company, monkeypatch, code):
    db = db_session
    cid = test_company.id
    p = period(db, cid)
    all_ok(monkeypatch)
    monkeypatch.setitem(CONTROLS, code, comparison(100, 110))
    first = run(db, cid, p, "first")
    second = run(db, cid, p, "second")
    assert audit.enqueue(db, cid, p.id, first.cutoff, "first").id == first.id
    rows = db.query(AuditFinding).filter_by(control=code).all()
    assert len(rows) == 2 and {r.evidence["difference"] for r in rows} == {
        "10.00",
        "-10.00",
    }
    assert db.query(AuditObservation).count() == 4
    assert not audit.close_check(db, cid, p, second) == []

    def fail(ctx, e):
        raise RuntimeError("prueba control fallido")

    monkeypatch.setitem(CONTROLS, code, fail)
    assert run(db, cid, p, "broken").state == "partial"
    assert all(r.state == "open" for r in rows)
    monkeypatch.setitem(CONTROLS, code, comparison(100, 100))
    ready = run(db, cid, p, "resolved")
    assert all(r.state == "resolved" for r in rows)
    assert audit.close_check(db, cid, p, ready) == []
    monkeypatch.setitem(CONTROLS, code, comparison(100, 110))
    run(db, cid, p, "again")
    assert all(r.state == "open" for r in rows)
    assert db.query(AuditFinding).count() == 2


def test_close_requires_current_evidence(
    db_session, test_company, test_user, monkeypatch
):
    db = db_session
    cid = test_company.id
    p = period(db, cid)
    all_ok(monkeypatch)
    first = run(db, cid, p, "first")
    p.start_date -= timedelta(hours=1)
    db.commit()
    assert not audit.close(db, cid, p.id, first.id, test_user.id, True)["eligible"]
    with pytest.raises(audit.Conflict):
        audit.close(db, cid, p.id, first.id, test_user.id)
    p.is_closed = True
    with pytest.raises(ValueError, match="Centro"):
        db.flush()
    db.rollback()
    second = run(db, cid, p, "second")
    assert audit.close(db, cid, p.id, second.id, test_user.id)["closure_id"]
    db.commit()
    assert p.is_closed
    with pytest.raises(audit.Conflict):
        audit.close(db, cid, p.id, second.id, test_user.id)


def test_api_filters_and_cross_company(
    client,
    auth_headers,
    db_session,
    test_company,
    test_company_b,
    test_user_non_super,
    non_super_auth_headers,
    monkeypatch,
):
    db = db_session
    cid = test_company.id
    p = period(db, cid)
    all_ok(monkeypatch)
    monkeypatch.setitem(CONTROLS, "C03", comparison(100, 101))
    path = "/api/v1/accounting/audit"
    params = {"company_id": cid}
    result = client.post(
        path + "/runs",
        params=params,
        headers=auth_headers,
        json={
            "period_id": p.id,
            "cutoff": audit.local_day(p.end_date).isoformat(),
            "request_key": "request",
        },
    )
    assert result.status_code == 202, result.text
    rid = result.json()["id"]
    assert (
        client.get(f"{path}/runs/{rid}", params=params, headers=auth_headers).json()[
            "state"
        ]
        == "complete"
    )
    test_user_non_super.permissions = [
        p for p in test_user_non_super.permissions if p.module != "accounting_audit"
    ]
    db.commit()
    by_doc = {**params, "period_id": p.id, "document": 100}
    items = client.get(path + "/findings", params=by_doc, headers=auth_headers).json()
    assert items["total"] == 1
    fid = items["entries"][0]["id"]
    assert (
        client.get(
            path + "/findings/export", params=by_doc, headers=auth_headers
        ).status_code
        == 200
    )
    assert client.get(
        f"{path}/findings/{fid}",
        params={"company_id": test_company_b.id},
        headers=auth_headers,
    ).status_code in (403, 404)
    assert (
        client.get(
            path + "/findings/export", params=by_doc, headers=non_super_auth_headers
        ).status_code
        == 403
    )
    row = items["entries"][0]
    body = dict(kind="verify", version=row["version"], detail="Verificar ajuste")
    assert (
        client.post(
            f"{path}/findings/{fid}/actions",
            json=body,
            params=params,
            headers=auth_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{path}/findings/{fid}/actions",
            json=body,
            params=params,
            headers=auth_headers,
        ).status_code
        == 409
    )


def test_justification(
    db_session, test_company, test_user, test_user_non_super, monkeypatch
):
    db = db_session
    cid = test_company.id
    p = period(db, cid)
    all_ok(monkeypatch)

    def warning(ctx, e):
        e.check("ok", 0, 0, "Comprobado")
        e.gap("warning", "Extracto", required=False)

    monkeypatch.setitem(CONTROLS, "C02", warning)
    run(db, cid, p, "first")
    row = db.query(AuditFinding).one()

    def action(kind, user, until=None):
        return audit.change(
            db,
            cid,
            row.id,
            user,
            SimpleNamespace(
                kind=kind, version=row.version, detail="Soporte", until=until
            ),
        )

    action("request_justification", test_user.id)
    with pytest.raises(audit.Conflict):
        action("justify", test_user.id, date.today())
    with pytest.raises(ValueError):
        action("justify", test_user_non_super.id, date.today() - timedelta(days=1))
    action("justify", test_user_non_super.id, date.today())
    assert row.state == "justified"
    assert audit.expired(row, date.today() + timedelta(days=1))


def test_actual_opposite_cash_and_opening(db_session, test_company, chart_of_accounts):
    from app.models.sql.accounting.cash_account import CashAccount
    from app.models.sql.inventory import Product
    from app.services.accounting_service import AccountingService
    from app.services.document_ledger import post

    db = db_session
    cid = test_company.id
    p = db.query(FiscalPeriod).one()
    t = AccountingService(db)
    caja = t._get_account_by_code(cid, "111001")
    otra = t._get_account_by_code(cid, "1110")
    db.add_all(
        [
            CashAccount(
                company_id=cid,
                name="A",
                initial_balance=100,
                current_balance=100,
                linked_account_id=caja.id,
            ),
            CashAccount(
                company_id=cid,
                name="B",
                initial_balance=100,
                current_balance=100,
                linked_account_id=otra.id,
            ),
            Product(
                company_id=cid,
                sku="falta-apertura",
                name="Prueba",
                stock_level=1,
                purchase_price=15,
                sale_price=20,
            ),
        ]
    )
    db.commit()
    post(db, cid, "APERTURA-PRUEBA", [(caja.id, 110), (otra.id, 90), ("3100", -200)])
    db.commit()
    r = run(db, cid, p, "cash")
    found = db.query(AuditFinding).filter_by(control="C01", severity="critical").all()
    assert len(found) == 2 and {f.evidence["difference"] for f in found} == {
        "10.00",
        "-10.00",
    }
    assert (
        db.query(AuditResult).filter_by(run_id=r.id, control="C05").one().state
        == "incomplete"
    )


def test_real_document_controls(db_session, test_company, chart_of_accounts, test_user):
    """Causación sana y discrepancias en auxiliares, intervención y fuente fiscal."""
    from decimal import Decimal
    from app.models.sql.accounting.bank_account import BankAccount
    from app.models.sql.accounting.bank_reconciliation import BankReconciliation
    from app.models.sql.accounting.cash_account import CashAccount
    from app.models.sql.accounting_events import FiscalPolicy
    from app.models.sql.partners import Partner
    from app.models.sql.wallet import Wallet, WalletTransaction
    from app.schemas.invoicing import InvoiceWithItemsCreate
    from app.schemas.purchase import PurchaseWithItemsCreate
    from app.services.accounting_service import AccountingService
    from app.services.invoicing_service import InvoicingService
    from app.services.purchase_service import PurchaseService

    db = db_session
    cid = test_company.id
    cnt = AccountingService(db)
    p = db.query(FiscalPeriod).one()
    today = date.today()
    db.add(
        FiscalPolicy(
            company_id=cid,
            concept="RETENCIONES",
            parameters={"reglas": []},
            approved_by=test_user.id,
            source="Prueba",
            starts=today - timedelta(days=10),
        )
    )
    customer = Partner(
        company_id=cid,
        name="Cliente",
        nit="4102",
        dv="1",
        responsibility_fiscal="RESPONSABLE IVA",
    )
    supplier = Partner(
        company_id=cid,
        name="Proveedor",
        nit="4103",
        dv="1",
        responsibility_fiscal="RESPONSABLE IVA",
        partner_type="SUPPLIER",
    )
    cash = CashAccount(
        company_id=cid,
        name="Caja",
        linked_account_id=cnt._get_account_by_code(cid, "111001").id,
    )
    bank = BankAccount(
        company_id=cid,
        name="Banco",
        bank_name="Prueba",
        account_number="003",
        linked_account_id=cnt._get_account_by_code(cid, "111010").id,
    )
    db.add_all([customer, supplier, cash, bank])
    db.commit()
    db.add(
        BankReconciliation(
            company_id=cid,
            bank_account_id=bank.id,
            statement_date=datetime.now(timezone.utc),
            statement_balance=0,
            system_balance=0,
            adjusted_balance=0,
            status="COMPLETED",
        )
    )
    db.commit()
    f = InvoicingService(db).create_invoice_with_items(
        InvoiceWithItemsCreate(
            invoice_type="SALE",
            partner_id=customer.id,
            issue_date=datetime.now(timezone.utc),
            status="ISSUED",
            total_amount=119,
            items=[
                dict(
                    description="Servicio",
                    quantity=1,
                    unit_price=100,
                    line_total=119,
                    tax_rate=19,
                    tax_amount=19,
                )
            ],
        ),
        cid,
    )
    purchase = PurchaseService(db).create_purchase(
        PurchaseWithItemsCreate(
            purchase_number="AUDIT-CP",
            status="ISSUED",
            payment_method="CREDIT",
            partner_id=supplier.id,
            items=[
                dict(description="Gasto", quantity=1, unit_price=100, line_total=100)
            ],
        ),
        cid,
        commit=True,
    )
    r = audit.enqueue(db, cid, p.id, today, "balanced")
    audit.execute(db, cid, r.id)
    db.commit()
    assert r.state == "complete"
    results = {x.control: x.state for x in db.query(AuditResult).filter_by(run_id=r.id)}
    for code in ("C02", "C03", "C04", "C05", "C06", "C07", "C08", "C09", "C11", "C12"):
        assert results[code] == "ok", (code, results[code])
    assert results["C01"] == "warning"
    f.balance_due = Decimal("90.00")
    f.items[0].tax_amount = Decimal("15.00")
    f.ledger = {
        **f.ledger,
        "retentions": [
            {
                "amount": "5.00",
                "account": "2110",
                "concept": "SERVICIOS",
                "kind": "subtotal",
            }
        ],
    }
    purchase.ledger = {**purchase.ledger, "due": "999.00"}
    wallet = Wallet(company_id=cid, partner_id=customer.id, balance=10)
    db.add(wallet)
    db.flush()
    db.add(
        WalletTransaction(
            wallet_id=wallet.id, transaction_type="DEPOSIT", amount=10, balance_after=10
        )
    )
    bank_row = db.query(BankReconciliation).one()
    bank_row.adjusted_balance = 1
    db.commit()
    r = audit.enqueue(db, cid, p.id, today, "discrepant")
    audit.execute(db, cid, r.id)
    db.commit()
    critical = {
        x.control for x in db.query(AuditFinding).filter_by(severity="critical")
    }
    assert {"C02", "C03", "C04", "C06", "C09", "C11"} <= critical


def test_worker_resume_and_company_context(
    db_session, test_company, test_company_b, monkeypatch
):
    from sqlalchemy.orm import sessionmaker
    from app.core.tenant_context import current_tenant_id
    from app.services.audit_worker import scan

    db = db_session
    factory = sessionmaker(bind=db.get_bind())
    all_ok(monkeypatch)
    for company in (test_company, test_company_b):
        p = period(db, company.id)
        job = audit.enqueue(
            db, company.id, p.id, audit.local_day(p.end_date), "restart"
        )
        if company.id == test_company.id:
            job.state = "running"
            job.started_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()

    def fail_one(ctx, e):
        if ctx.cid == test_company.id:
            raise RuntimeError("Interrupción de control")
        e.check("one", 1, 1, "Prueba")

    monkeypatch.setitem(CONTROLS, "C01", fail_one)
    scan(factory=factory)
    assert current_tenant_id.get() is None
    db.expire_all()
    assert [r.state for r in db.query(AuditRun).order_by(AuditRun.company_id)] == [
        "partial",
        "complete",
    ]


def test_c07_c08_c12_detect_imported_anomalies(
    db_session, test_company, chart_of_accounts, test_user
):
    from sqlalchemy import update
    from app.models.sql.accounting.journal_entry import JournalEntry
    from app.models.sql.accounting.journal_entry_line import JournalEntryLine
    from app.models.sql.accounting_events import PeriodClosure
    from app.services.document_ledger import post

    db = db_session
    cid = test_company.id
    p = db.query(FiscalPeriod).one()
    when = datetime.now(timezone.utc)
    entry = post(db, cid, "IMPORT-1", [("111001", 10), ("3100", -10)], when)
    db.commit()
    # Simular un archivo histórico inconsistente que antecede al validador de asientos.
    db.execute(
        update(JournalEntryLine)
        .where(
            JournalEntryLine.journal_entry_id == entry,
            JournalEntryLine.debit_amount > 0,
        )
        .values(debit_amount=11)
    )
    db.execute(
        update(JournalEntry).where(JournalEntry.id == entry).values(created_at=when)
    )
    db.add(
        PeriodClosure(
            company_id=cid,
            period_id=p.id,
            version=0,
            closed_by=test_user.id,
            closed_at=when - timedelta(minutes=5),
        )
    )
    db.commit()
    db.expire_all()
    r = audit.enqueue(db, cid, p.id, date.today(), "reimport")
    audit.execute(db, cid, r.id)
    db.commit()
    critical = {
        row.control for row in db.query(AuditFinding).filter_by(severity="critical")
    }
    assert {"C07", "C08", "C12"} <= critical


def test_c10_consumption_anomaly(db_session, test_company, chart_of_accounts):
    from app.models.sql.partners import Partner
    from app.models.sql.inventory import Product
    from app.models.sql.repair import RepairOrder, RepairItem
    from app.services.repair_service import RepairService

    db = db_session
    cid = test_company.id
    p = db.query(FiscalPeriod).one()
    customer = Partner(
        company_id=cid,
        name="Cliente",
        nit="5902",
        dv="1",
        responsibility_fiscal="RESPONSABLE IVA",
    )
    product = Product(
        company_id=cid,
        sku="taller",
        name="Pieza",
        purchase_price=10,
        sale_price=20,
        stock_level=5,
    )
    db.add_all([customer, product])
    db.flush()
    order = RepairOrder(
        company_id=cid,
        partner_id=customer.id,
        order_number="AUDIT-TALLER",
        status="READY",
    )
    db.add(order)
    db.flush()
    part = RepairItem(
        repair_order_id=order.id,
        product_id=product.id,
        description="Pieza",
        quantity=1,
        unit_cost=20,
    )
    db.add(part)
    db.commit()
    RepairService(db).consume_part(order.id, part.id, cid)
    db.commit()
    r = audit.enqueue(db, cid, p.id, date.today(), "workshop-ok")
    audit.execute(db, cid, r.id)
    db.commit()
    assert (
        db.query(AuditResult).filter_by(run_id=r.id, control="C10").one().state
        == "warning"
    )
    part.consumed_quantity = 2
    db.commit()
    r = audit.enqueue(db, cid, p.id, date.today(), "workshop-bad")
    audit.execute(db, cid, r.id)
    db.commit()
    assert (
        db.query(AuditFinding)
        .filter_by(control="C10", severity="critical")
        .one()
        .evidence["difference"]
        == "-1.00"
    )
