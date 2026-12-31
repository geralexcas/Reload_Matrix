"""Escenarios reproducibles de la revisión 787df33. Retirar cada xfail al corregir su causa."""

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
import pytest
from app.models.sql.accounting.bank_account import BankAccount
from app.models.sql.accounting.cash_account import CashAccount
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.inventory import Product
from app.models.sql.partners import Partner
from app.models.sql.repair import RepairOrder, RepairItem
from app.services.accounting_service import AccountingService
from app.services.repair_service import RepairService
from app.services.invoicing_service import InvoicingService
from app.services.purchase_service import PurchaseService
from app.schemas.payment import POSPayment
from app.schemas.purchase import PurchaseWithItemsCreate, PurchasePaymentCreate
from app.schemas.invoicing import InvoiceWithItemsCreate


@pytest.fixture
def negocio(db_session, test_company, chart_of_accounts, request):
    db = db_session
    modo = getattr(request, "param", "taller")
    test_company.name = modo
    cid = test_company.id
    cont = AccountingService(db)
    cliente, proveedor = [
        Partner(
            name=tipo, company_id=cid, partner_type=tipo, nit=nit, dv="1",
            responsibility_fiscal="RESPONSABLE IVA",
        )
        for tipo, nit in (("CUSTOMER", "910000001"), ("SUPPLIER", "910000002"))
    ]
    caja = CashAccount(
        name="Caja",
        company_id=cid,
        initial_balance=500,
        current_balance=500,
        linked_account_id=cont._get_account_by_code(cid, "111001").id,
    )
    banco = BankAccount(
        name="Banco",
        bank_name="Prueba",
        account_number="123",
        company_id=cid,
        initial_balance=300,
        current_balance=300,
        linked_account_id=cont._get_account_by_code(cid, "111010").id,
    )
    db.add_all([cliente, proveedor, caja, banco])
    apertura = cont.create_opening_entry(
        cid, Decimal(800), Decimal(500), Decimal(300), commit=True
    )
    esperado = {(cid, apertura.reference): {"111001": 500, "111010": 300, "3100": -800}}
    return SimpleNamespace(
        db=db,
        cid=cid,
        caja=caja,
        banco=banco,
        cliente=cliente,
        proveedor=proveedor,
        cont=cont,
        apertura=apertura,
        esperado=esperado,
    )


@pytest.mark.parametrize("negocio", ["comercio", "servicios", "taller"], indirect=True)
def test_apertura(negocio):
    n = negocio
    assert n.cliente.id != n.proveedor.id
    assert n.esperado[n.cid, n.apertura.reference] == {
        l.account.code: l.debit_amount - l.credit_amount for l in n.apertura.lines
    }
    assert n.caja.current_balance + n.banco.current_balance == 800


def orden(n, pago=None, facturar=True):
    x = Product(
        sku="A",
        name="Pantalla",
        purchase_price=60,
        sale_price=100,
        stock_level=10,
        company_id=n.cid,
    )
    o = RepairOrder(
        order_number="OT1", company_id=n.cid, partner_id=n.cliente.id, status="READY"
    )
    n.db.add_all([x, o])
    n.db.flush()
    n.db.add(
        RepairItem(
            repair_order_id=o.id,
            description="Pantalla",
            product_id=x.id,
            quantity=1,
            unit_cost=100,
        )
    )
    n.db.commit()
    r = RepairService(n.db)
    f = (
        r.create_invoice_from_repair(o.id, n.cid, pago, commit=True)
        if facturar
        else None
    )
    return x, o, r, f


@pytest.mark.parametrize("caso", ["costo", "stock", "abono", "posterior", "libro"])
def test_taller(negocio, caso):
    n = negocio
    pago = (
        POSPayment(
            is_paid=True,
            amount_paid=40,
            payment_account_id=n.caja.id,
            payment_account_type="CASH",
        )
        if caso == "abono"
        else None
    )
    x, o, r, f = orden(n, pago)
    if caso == "costo":
        assert n.cont.get_estado_resultados(n.cid)["total_costos"] == 60
    if caso == "abono":
        assert (f.status, n.caja.current_balance) == ("PARTIAL", 540)
    if caso == "posterior":
        InvoicingService(n.db).pay_invoice(f.id, n.cid, "CASH", n.caja.id)
    r.cancel_repair_order(o.id, n.cid, commit=True)
    if caso == "stock":
        assert x.stock_level == 10
    if caso == "posterior":
        assert (
            sum(
                l.debit_amount - l.credit_amount
                for j in n.db.query(JournalEntry)
                for l in j.lines
                if l.account_id == n.caja.linked_account_id
            )
            == 500
        )
    if caso == "libro":
        assert n.cont.get_libro_ventas(n.cid)["totals"]["total_facturas"] == 0


def test_cabecera(negocio):
    n = negocio
    venta = InvoiceWithItemsCreate(
        invoice_type="SALE",
        partner_id=n.cliente.id,
        issue_date=datetime.now(timezone.utc),
        total_amount=150,
        is_paid=True,
        payment_method="CASH",
        payment_account_type="CASH",
        payment_account_id=n.caja.id,
        items=[
            dict(
                description="Servicio",
                quantity=1,
                unit_price=100,
                discount=0,
                tax_rate=0,
                tax_amount=0,
                line_total=100,
            )
        ],
    )
    from app.models.sql.invoicing import Invoice

    with pytest.raises(ValueError, match="no coincide"):
        InvoicingService(n.db).create_invoice_with_items(venta, n.cid)
    assert not n.db.query(Invoice).count()
    assert n.caja.current_balance == 500


@pytest.mark.parametrize("caso", ["deuda", "anular", "sin_caja"])
def test_proveedor(negocio, caso):
    n = negocio
    b = PurchaseService(n.db)
    z = b.create_purchase(
        PurchaseWithItemsCreate(
            purchase_number="X1",
            partner_id=n.proveedor.id,
            purchase_date=datetime.now(timezone.utc),
            payment_method="CREDIT",
            status="ISSUED",
            items=[
                dict(description="Bien", quantity=1, unit_price=100, line_total=100)
            ],
        ),
        n.cid,
        commit=True,
    )
    if caso == "sin_caja":
        n.db.delete(n.caja)
        n.db.commit()
    try:
        b.register_payment(
            z.id, PurchasePaymentCreate(payment_method="CASH", amount=100, payment_account_id=n.caja.id), n.cid
        )
        n.db.commit()
    except ValueError:
        if caso != "sin_caja":
            raise
        n.db.rollback()
    if caso == "sin_caja":
        assert z.status != "PAID"
    elif caso == "anular":
        b.cancel_purchase(z.id,n.cid,commit=True,refund=True)
        assert n.caja.current_balance==500
    else:
        assert (
            sum(
                l.credit_amount - l.debit_amount
                for j in n.db.query(JournalEntry)
                for l in j.lines
                if l.account.code == "2205"
            )
            == 0
        )


def test_diagnostico(negocio, test_company_b):
    from app.services.accounting_diagnostic import diagnostico
    from sqlalchemy import event

    n = negocio
    n.db.add_all([JournalEntry(company_id=n.cid, reference="INV-1") for _ in range(2)])
    n.db.commit()
    cid, otro = n.cid, test_company_b.id

    def solo_lectura(conn, cursor, statement, *args):
        assert statement.strip().upper().startswith("SELECT")

    event.listen(n.db.connection(), "before_cursor_execute", solo_lectura)
    d = diagnostico(n.db, cid)
    assert len(d["ambiguas"]["INV-1"]) == 2
    assert len(d["aperturas"]) == 1 and len(d["periodos"]) == 1
    assert not diagnostico(n.db, otro)["referencias"]
    event.remove(n.db.connection(), "before_cursor_execute", solo_lectura)


def test_transferencia_idempotente(client, auth_headers, negocio):
    n = negocio
    url = f"/api/v1/treasury/transfer/?company_id={n.cid}"
    headers = {**auth_headers, "Idempotency-Key": "traslado-1"}
    data = dict(
        from_account_type="CASH",
        from_account_id=n.caja.id,
        to_account_type="BANK",
        to_account_id=n.banco.id,
        amount=100,
        description="Traslado",
        reference="A",
    )
    response = client.post(url, headers=headers, json=data)
    assert response.status_code == 201, response.text
    assert response.json() == client.post(url, headers=headers, json=data).json()
    assert (
        client.post(url, headers=headers, json={**data, "amount": 90}).status_code
        == 409
    )
    n.db.expire_all()
    assert n.caja.current_balance == 400 and n.banco.current_balance == 400


def test_cobro_idempotente(client, auth_headers, negocio):
    n = negocio
    x, o, r, f = orden(n)
    url = f"/api/v1/invoicing/{f.id}/pay?company_id={n.cid}"
    headers = {**auth_headers, "Idempotency-Key": "abono-1"}
    data = dict(payment_method="CASH", payment_account_id=n.caja.id)
    response = client.post(url, headers=headers, json=data)
    assert response.status_code == 200, response.text
    assert response.json() == client.post(url, headers=headers, json=data).json()
    assert (
        client.post(
            url, headers=headers, json={**data, "payment_method": "CARD"}
        ).status_code
        == 409
    )
    n.db.expire_all()
    assert n.caja.current_balance == 600


def test_facturar_orden_una_vez(client, auth_headers, negocio):
    n = negocio
    x, o, _, _ = orden(n, facturar=False)
    url = f"/api/v1/repair/{o.id}/generate-invoice/?company_id={n.cid}"
    headers = {**auth_headers, "Idempotency-Key": "orden-1"}
    data = dict(
        is_paid=True,
        payment_account_id=n.caja.id,
        payment_account_type="CASH",
        amount_paid=100,
        payment_method="CASH",
    )
    response = client.post(url, headers=headers, json=data)
    assert response.status_code == 200, response.text
    assert response.json() == client.post(url, headers=headers, json=data).json()
    n.db.expire_all()
    assert n.caja.current_balance == 600 and x.stock_level == 9
