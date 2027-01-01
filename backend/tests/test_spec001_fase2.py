from app.services.fiscal_rules import local_day
from datetime import date, datetime, timezone
from decimal import Decimal as D
import pytest
from app.models.sql.accounting_events import FiscalPolicy
from app.services.fiscal_rules import calculate, policy, retentions


def test_pa09_vigencias(db_session, test_company, test_user):
    db = db_session
    test_company.regimen = "SIMPLE"
    cid = test_company.id

    def rule(concept, params, start, end=None):
        db.add(
            FiscalPolicy(
                company_id=cid,
                concept=concept,
                parameters=params,
                starts=start,
                ends=end,
                approved_by=test_user.id,
                source="Prueba",
            )
        )

    rule("IVA", {"responsable": False}, date(2026, 1, 1), date(2026, 6, 30))
    rule("IVA", {"responsable": True, "descontable": "0.5"}, date(2026, 7, 1))
    rule(
        "RETENCIONES",
        {
            "agente": True,
            "reglas": [
                dict(
                    concepto="BIENES",
                    terceros=[9],
                    base="subtotal",
                    min_uvt=1,
                    cuenta="2110",
                    tarifa="0.025",
                )
            ],
        },
        date(2026, 1, 1),
    )
    db.commit()
    before = policy(db, cid, datetime(2026, 7, 1, 4, 59, tzinfo=timezone.utc))
    after = policy(db, cid, datetime(2026, 7, 1, 5, tzinfo=timezone.utc))
    assert before["uvt"] == 52374 and not before["responsible"] and after["responsible"]
    assert calculate(1, 100, 0, 19, before, True) == (100, 19, 0)
    assert calculate(1, 100, 0, 19, after, True) == (100, 19, D("9.50"))
    assert calculate(1, 100, 0, 19, after) == (100, 19, 0)
    with pytest.raises(ValueError):
        calculate(1, 100, 0, 19, before)
    assert not retentions(after, 9, 52373, 0, True, "BIENES")
    assert retentions(after, 9, 52374, 0, True, "BIENES")[0]["amount"] == "1309.35"
    assert not retentions(after, 8, 52374, 0, True, "BIENES")
    assert policy(db, cid, date(2027, 1, 1))["uvt"] is None
    assert before == policy(db, cid, date(2026, 6, 30))


from test_spec001_flujos import negocio
from app.services.invoicing_service import InvoicingService
from app.schemas.invoicing import InvoiceWithItemsCreate
from app.models.sql.inventory import Product
from app.models.sql.wallet import Wallet


def sale(n, status="ISSUED", **kw):
    p = Product(
        company_id=n.cid,
        sku="F2",
        name="Artículo",
        purchase_price=60,
        sale_price=100,
        stock_level=10,
    )
    n.db.add(p)
    n.db.commit()
    data = InvoiceWithItemsCreate(
        partner_id=n.cliente.id,
        invoice_type="SALE",
        issue_date=datetime.now(timezone.utc),
        status=status,
        total_amount=119,
        items=[
            dict(
                product_id=p.id,
                description="Prueba",
                quantity=1,
                unit_price=100,
                tax_rate=19,
                tax_amount=19,
                line_total=119,
            )
        ],
        **kw,
    )
    return p, InvoicingService(n.db).create_invoice_with_items(data, n.cid)


def test_borrador(negocio):
    n = negocio
    p, f = sale(n, "DRAFT")
    assert p.stock_level == 10 and not f.ledger["payments"]
    assert n.cont.get_estado_resultados(n.cid)["total_ingresos"] == 0
    issued = InvoicingService(n.db).publish_draft(f.id, n.cid)
    n.db.commit()
    assert issued.id == f.id and p.stock_level == 9 and issued.balance_due == 119


def test_pa01(negocio):
    n = negocio
    p, f = sale(
        n,
        is_paid=True,
        payment_method="CASH",
        payment_account_id=n.caja.id,
        amount_paid=150,
    )
    assert (p.stock_level, n.caja.current_balance, f.change_due) == (9, 619, 31)
    assert n.cont.get_estado_resultados(n.cid)["utilidad_neta"] == 40
    p.purchase_price = 90
    n.db.commit()
    InvoicingService(n.db).cancel_invoice(f.id, n.cid)
    assert (p.stock_level, p.purchase_price, n.caja.current_balance) == (10, 87, 500)


def test_mixto(negocio):
    n = negocio
    w = Wallet(company_id=n.cid, partner_id=n.cliente.id, balance=30)
    n.db.add(w)
    n.db.commit()
    p, f = sale(
        n,
        is_paid=True,
        payment_method="BANK_TRANSFER",
        payment_account_id=n.banco.id,
        amount_paid=70,
        wallet_amount_applied=30,
    )
    assert (f.balance_due, w.balance, n.banco.current_balance) == (19, 0, 370)
    v = InvoicingService(n.db)
    with pytest.raises(ValueError):
        v.pay_invoice(f.id, n.cid, "WALLET")
    v.pay_invoice(f.id, n.cid, "CASH", n.caja.id, amount_paid=29, advance=True)
    assert f.status == "PAID" and w.balance == 10
    v.cancel_invoice(f.id, n.cid)
    assert (n.caja.current_balance, n.banco.current_balance, w.balance) == (
        500,
        300,
        30,
    )


def test_pa08_notas(client, auth_headers, negocio):
    from app.models.sql.credit_debit_notes import CreditDebitNote

    n = negocio
    v = InvoicingService(n.db)
    data = InvoiceWithItemsCreate(
        partner_id=n.cliente.id,
        invoice_type="SALE",
        issue_date=datetime.now(timezone.utc),
        status="ISSUED",
        total_amount=224,
        items=[
            dict(
                description="IVA reducido",
                quantity=1,
                unit_price=100,
                tax_rate=5,
                tax_amount=5,
                line_total=105,
            ),
            dict(
                description="IVA general",
                quantity=1,
                unit_price=100,
                tax_rate=19,
                tax_amount=19,
                line_total=119,
            ),
        ],
    )
    f = v.create_invoice_with_items(data, n.cid)
    f.estado_dian = "ACEPTADO"
    n.db.commit()
    base = f"/api/v1/invoicing/credit-debit-notes"
    params = {"company_id": n.cid}
    headers = {**auth_headers, "Idempotency-Key": "nota1"}
    payload = dict(
        original_invoice_id=f.id,
        note_type="CREDIT",
        reason="Devolución",
        amount=105,
        items=[dict(invoice_item_id=f.items[0].id, base=100)],
    )
    r = client.post(base + "/", json=payload, params=params, headers=headers)
    assert r.status_code == 201, r.text
    assert (
        client.post(base + "/", json=payload, params=params, headers=headers).json()
        == r.json()
    )
    nid = r.json()["id"]
    assert n.db.get(CreditDebitNote, nid).estado_dian == "BORRADOR"
    assert n.cont.get_libro_ventas(n.cid)["totals"]["total_iva_5"] == 5
    response = client.post(
        f"{base}/{nid}/send-to-dian", params=params, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    response = client.post(
        f"{base}/{nid}/response",
        json={"accepted": True, "evidence": "Soporte sintético"},
        params=params,
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    n.db.expire_all()
    assert f.balance_due == 119
    book = n.cont.get_libro_ventas(n.cid)["totals"]
    assert (book["total_iva_19"], book["total_iva_5"], book["total_facturas"]) == (
        19,
        0,
        119,
    )
    r = client.post(base + "/", json=payload, params=params, headers=auth_headers)
    assert r.status_code == 400, r.text


def test_pa14_corte(db_session, test_company, chart_of_accounts):
    from datetime import timedelta
    from app.services.accounting_service import AccountingService
    from app.services.document_ledger import post
    from app.models.sql.fiscal_period import FiscalPeriod
    from app.services.accounting_integrity import BOGOTA

    db = db_session
    cid = test_company.id
    when = datetime(2026, 1, 31, 23, 59, tzinfo=BOGOTA)
    period = db.query(FiscalPeriod).one()
    period.start_date = when - timedelta(days=60)
    period.end_date = when + timedelta(days=100)
    db.commit()
    post(db, cid, "ENERO", [("1130", D(100)), ("4100", D(-100))], when)
    post(db, cid, "FEB", [("1130", D(30)), ("4100", D(-30))], when + timedelta(hours=1))
    post(
        db,
        cid,
        "MAR",
        [("111001", D(100)), ("1130", D(-100))],
        datetime(2026, 3, 1, 9, tzinfo=BOGOTA),
    )
    db.commit()
    service = AccountingService(db)
    balance = service.get_balance_general(cid, date(2026, 2, 28))
    assert balance["total_activos"] == 130 and balance["total_patrimonio"] == 130
    assert (
        service.get_estado_resultados(cid, date(2026, 1, 1), date(2026, 1, 31))[
            "total_ingresos"
        ]
        == 100
    )
    post(
        db,
        cid,
        "TRASLADO",
        [("4100", D(130)), ("3300", D(-130))],
        datetime(2026, 3, 2, 8, tzinfo=BOGOTA),
    )
    db.commit()
    assert service.get_balance_general(cid, date(2026, 3, 2))["total_patrimonio"] == 130


def test_pa03_consumo_y_garantia(negocio):
    from test_spec001_flujos import orden

    n = negocio
    product, work, service, _ = orden(n, facturar=False)
    service.consume_part(work.id, work.items[0].id, n.cid)
    assert product.stock_level == 9
    work.warranty_applied = True
    n.db.commit()
    f = service.create_invoice_from_repair(work.id, n.cid, commit=True)
    assert product.stock_level == 9 and f.total_amount == 0
    assert n.cont.get_estado_resultados(n.cid)["total_costos"] == 60
    service.cancel_repair_order(work.id, n.cid, commit=True)
    assert product.stock_level == 10
    assert n.cont.get_estado_resultados(n.cid)["total_costos"] == 0


def test_reconocer_saldo_a_favor(negocio):
    n = negocio
    _, invoice = sale(n, is_paid=True, payment_account_id=n.caja.id, amount_paid=40)
    InvoicingService(n.db).cancel_invoice(invoice.id, n.cid, refund=False)
    wallet = (
        n.db.query(Wallet).filter_by(partner_id=n.cliente.id, company_id=n.cid).one()
    )
    assert n.caja.current_balance == 540 and wallet.balance == 40


def test_compra_contado_y_tarjeta(negocio):
    from app.services.purchase_service import PurchaseService
    from app.schemas.purchase import PurchaseWithItemsCreate

    n = negocio
    for method, account_id, expected_cash in (
        ("CASH", n.caja.id, 400),
        ("CREDIT_CARD", None, 400),
    ):
        sale = PurchaseWithItemsCreate(
            purchase_number=method,
            partner_id=n.proveedor.id,
            payment_method=method,
            payment_account_id=account_id,
            status="ISSUED",
            items=[
                dict(
                    description="Servicio recibido",
                    quantity=1,
                    unit_price=100,
                    line_total=100,
                )
            ],
        )
        purchase = PurchaseService(n.db).create_purchase(sale, n.cid, commit=True)
        assert purchase.status == "PAID" and n.caja.current_balance == expected_cash
        assert len(purchase.ledger["payments"]) == 1
    assert n.cont.get_estado_resultados(n.cid)["total_gastos"] == 200


def test_auxiliar_350_sin_estimacion_renta(client, auth_headers, negocio):
    n = negocio
    _, invoice = sale(n)
    res = client.get(
        "/api/v1/accounting/formulario-350/",
        params={
            "company_id": n.cid,
            "year": local_day(invoice.issue_date).year,
        },
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "INCOMPLETO"
    assert res.json()["usable_as_final"] is False
    assert "impuesto_renta" not in res.json()


def test_resultados_respetan_dia_contable_colombiano(negocio):
    from sqlalchemy import update
    from app.models.sql.accounting.journal_entry import JournalEntry

    n = negocio
    sale(n)
    # En Colombia todavía es 31 de diciembre.
    n.db.execute(
        update(JournalEntry)
        .where(JournalEntry.company_id == n.cid)
        .values(entry_date=datetime(2027, 1, 1, 2, tzinfo=timezone.utc))
    )
    n.db.commit()
    assert n.cont.get_estado_resultados(n.cid, date(2026, 12, 31), date(2026, 12, 31))["utilidad_neta"] == 40
    assert n.cont.get_estado_resultados(n.cid, date(2027, 1, 1), date(2027, 1, 1))["total_ingresos"] == 0
