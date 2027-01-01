"""Recorridos de calidad de los módulos contables y sus auxiliares."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.models.sql.accounting.bank_account import BankAccount
from app.models.sql.accounting.cash_account import CashAccount
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.inventory import Product
from app.models.sql.partners import Partner
from app.models.sql.wallet import Wallet
from app.schemas import inventory, partners, treasury
from app.services.accounting_service import AccountingService
from app.services.inventory_service import InventoryService
from app.services.partner_service import PartnerService
from app.services.treasury_service import TreasuryService
from app.services.wallet_service import WalletService
from app.services.purchase_service import PurchaseService
from app.services.repair_service import RepairService


@pytest.fixture
def auxiliares(db_session, test_company, chart_of_accounts):
    cid = test_company.id
    cont = AccountingService(db_session)
    codigo = lambda code: cont._get_account_by_code(cid, code).id
    caja = CashAccount(name="Caja calidad", company_id=cid, linked_account_id=codigo("111001"),
                       initial_balance=0, current_balance=500)
    banco = BankAccount(name="Banco calidad", bank_name="Banco", account_number="123",
                        company_id=cid, linked_account_id=codigo("111010"),
                        initial_balance=0, current_balance=300)
    monedero = Wallet(company_id=cid, balance=100, currency="COP", is_active=True)
    db_session.add_all([caja, banco, monedero])
    db_session.commit()
    return cid, caja, banco, monedero, codigo


def test_tesoreria_movimientos_y_conciliacion(db_session, auxiliares):
    cid, caja, banco, _, codigo = auxiliares
    servicio = TreasuryService(db_session)
    contra = codigo("3100")
    deposito = servicio.deposit("CASH", caja.id, Decimal(50), "Ingreso", "CAL-1", cid,
                                contra_account_id=contra)
    retiro = servicio.withdraw("CASH", caja.id, Decimal(20), "Salida", "CAL-2", cid,
                               contra_account_id=contra)
    salida, entrada = servicio.transfer("CASH", caja.id, "BANK", banco.id, Decimal(100),
                                        "Traslado", "CAL-3", cid)
    assert deposito.journal_entry_id and retiro.journal_entry_id
    assert salida.journal_entry_id == entrada.journal_entry_id
    assert caja.current_balance == 430 and banco.current_balance == 400
    assert len(servicio.get_cash_account_transactions(caja.id, cid)) == 3
    assert len(servicio.get_bank_account_transactions(banco.id, cid)) == 1
    comision = servicio.record_bank_fee(banco.id, Decimal(10), "Comisión", "CAL-4", cid)
    interes = servicio.record_bank_interest(banco.id, Decimal(5), "Interés", "CAL-5", cid)
    assert comision.journal_entry_id and interes.journal_entry_id
    assert banco.current_balance == 395
    recon = servicio.create_reconciliation(treasury.BankReconciliationCreate(
        bank_account_id=banco.id, statement_date=datetime.now(timezone.utc),
        statement_balance=Decimal(395)), cid)
    linea = servicio.match_transaction(recon.id, treasury.MatchTransactionRequest(
        treasury_transaction_id=entrada.id, statement_date=datetime.now(timezone.utc)), cid)
    assert linea.is_matched
    servicio.add_outstanding_item(recon.id, treasury.AddOutstandingItemRequest(
        item_type="OUTSTANDING_DEPOSIT", amount=Decimal(10), description="En tránsito"), cid)
    servicio.add_outstanding_item(recon.id, treasury.AddOutstandingItemRequest(
        item_type="OUTSTANDING_CHECK", amount=Decimal(10), description="Cheque"), cid)
    final = servicio.complete_reconciliation(recon.id, cid)
    assert final.is_balanced and final.adjusted_balance == 395
    assert servicio.get_reconciliation_by_id(recon.id, cid).id == recon.id
    assert servicio.get_reconciliations(cid, banco.id)
    with pytest.raises(ValueError, match="completed"):
        servicio.match_transaction(recon.id, treasury.MatchTransactionRequest(
            treasury_transaction_id=entrada.id, statement_date=datetime.now(timezone.utc)), cid)
    assert servicio.get_treasury_summary(cid)
    assert servicio.get_cash_flow(cid)
    assert len(servicio.get_treasury_transactions(cid)) == 6


def test_tesoreria_cuentas_y_rechazos(db_session, auxiliares):
    cid, caja, banco, _, codigo = auxiliares
    s = TreasuryService(db_session)
    nueva = s.create_bank_account(treasury.BankAccountCreate(
        name="Cuenta secundaria", bank_name="Banco", account_number="456",
        linked_account_id=codigo("111010")), cid)
    nueva_caja = s.create_cash_account(treasury.CashAccountCreate(
        name="Caja secundaria", linked_account_id=codigo("111001")), cid)
    assert s.update_bank_account(nueva.id, treasury.BankAccountUpdate(name="Cuenta"), cid).name == "Cuenta"
    assert s.update_cash_account(nueva_caja.id, treasury.CashAccountUpdate(name="Caja"), cid).name == "Caja"
    assert len(s.get_bank_accounts(cid)) == 2 and len(s.get_cash_accounts(cid)) == 2
    assert s.deactivate_bank_account(nueva.id, cid)
    assert s.deactivate_cash_account(nueva_caja.id, cid)
    with pytest.raises(ValueError):
        s.deactivate_bank_account(banco.id, cid)
    with pytest.raises(ValueError):
        s.deactivate_cash_account(caja.id, cid)
    for tipo, ident, contra in [("CASH", caja.id, None), ("BANK", banco.id, None), ("BAD", 1, None)]:
        with pytest.raises(ValueError):
            s.deposit(tipo, ident, Decimal(1), "", "", cid, contra_account_id=contra)
    with pytest.raises(ValueError):
        s.withdraw("CASH", caja.id, Decimal(9999), "", "", cid, contra_account_id=codigo("3100"))
    assert s.get_bank_account_by_id(-1, cid) is None
    assert s.get_cash_account_by_id(-1, cid) is None


def test_monedero_con_tesoreria_y_puntos(db_session, auxiliares):
    cid, caja, _, wallet, _ = auxiliares
    s = WalletService(db_session)
    entrada = s.deposit(wallet.id, Decimal(30), "Anticipo", cid, account_type="CASH", account_id=caja.id, commit=True)
    salida = s.withdraw(wallet.id, Decimal(10), "Devolución", cid, account_type="CASH", account_id=caja.id, commit=True)
    assert entrada.balance_after == 130 and salida.balance_after == 120
    assert caja.current_balance == 520
    assert len(s.get_transactions(wallet.id, cid)) == 2
    s.add_loyalty_points(wallet.id, Decimal(25), cid, commit=True)
    s.redeem_loyalty_points(wallet.id, Decimal(5), cid, commit=True)
    resumen = s.get_loyalty_summary(wallet.id, cid)
    assert resumen["loyalty_points"] == 20
    with pytest.raises(ValueError):
        s.redeem_loyalty_points(wallet.id, Decimal(100), cid)
    with pytest.raises(ValueError):
        s.get_transactions(-1, cid)
    assert s.get_wallets(cid)


def test_inventario_kardex_y_costo_promedio(db_session, test_company):
    cid = test_company.id
    s = InventoryService(db_session)
    producto = s.create_product(inventory.ProductCreate(
        sku="CAL-A", barcode="ABC123", name="Pieza", purchase_price=60, sale_price=100,
        stock_level=10, min_stock_level=2, skip_initial_stock_purchase=True), cid, commit=True)
    assert s.get_product_by_barcode("ABC123", cid).id == producto.id
    assert s.check_stock_availability(producto.id, 10, cid)
    s.deduct_stock(producto.id, Decimal(8), cid, commit=True)
    assert s.get_low_stock_products(cid)[0].id == producto.id
    s.add_stock(producto.id, Decimal(2), cid, unit_price=Decimal(100), commit=True)
    assert producto.stock_level == 4 and producto.purchase_price == 80
    s.adjust_stock_level(producto.id, Decimal(1), cid, commit=True)
    assert producto.stock_level == 5
    with pytest.raises(ValueError):
        s.adjust_stock_level(producto.id, Decimal(-6), cid)
    with pytest.raises(ValueError):
        s.deduct_stock(producto.id, Decimal(6), cid)
    assert not s.check_stock_availability(-1, 1, cid)
    assert s.get_products(cid)


def test_terceros_y_consultas_auxiliares(db_session, test_company):
    cid = test_company.id
    s = PartnerService(db_session)
    tercero = s.create_partner(partners.PartnerCreate(name="Cliente", partner_type="CUSTOMER"), cid, commit=True)
    assert s.get_partner_by_id(tercero.id, cid).name == "Cliente"
    assert s.get_partners(cid)
    assert s.delete_partner(tercero.id, cid, commit=True)
    compras = PurchaseService(db_session)
    assert compras.get_accounts_payable(cid)["summary"]["total_pending"] == 0
    assert compras.get_statistics(cid).total_purchases == 0
    assert compras.calculate_balance_due(-1, cid) == 0
    taller = RepairService(db_session)
    assert taller.get_repair_orders(cid) == []
    assert taller.get_warranties(cid) == []
    assert taller.check_expired_warranties(cid) == []


RUTAS = [
    "accounting/chart-of-accounts/", "accounting/journal-entries/",
    "accounting/trial-balance", "accounting/libro-mayor/", "accounting/libro-ventas/",
    "accounting/libro-compras/", "accounting/declaracion-iva/",
    "accounting/reporte-retenciones/", "accounting/reporte-egresos/",
    "accounting/reporte-ingresos/", "accounting/reporte-patrimonio/",
    "accounting/estado-resultados/", "accounting/balance-general/",
    "accounting/formulario-350/", "accounting/retenciones/auxiliar/",
    "treasury/bank-accounts/", "treasury/cash-accounts/", "treasury/checks/",
    "treasury/summary/", "treasury/cash-flow/", "treasury/transactions/",
    "treasury/reconciliations/", "purchases/", "purchases/statistics",
    "purchases/accounts-payable", "repair/", "repair/warranties/",
    "repair/technicians/", "inventory/", "inventory/categories", "inventory/low-stock/",
    "partners/", "invoicing/", "invoicing/credit-debit-notes/", "wallet/",
]

def test_consultas_autorizadas(client, auth_headers, test_company, chart_of_accounts):
  for ruta in RUTAS:
    params = {"company_id": test_company.id}
    if "350" in ruta or "auxiliar" in ruta:
        params["year"] = 2026
    response = client.get("/api/v1/" + ruta, params=params, headers=auth_headers)
    assert response.status_code == 200, (ruta, response.text)


def test_asientos_manuales_y_auxiliares(db_session, auxiliares):
    from app.schemas import accounting as esquema
    cid, caja, _, _, codigo = auxiliares
    s = AccountingService(db_session)
    fecha = datetime.now(timezone.utc)
    lineas = [
        esquema.JournalEntryLineCreate(account_id=codigo("111001"), debit_amount=100),
        esquema.JournalEntryLineCreate(account_id=codigo("3100"), credit_amount=100),
    ]
    asiento = s.create_journal_entry_with_lines(esquema.JournalEntryWithLinesCreate(
        entry_date=fecha, description="Aporte", reference="CAL-MANUAL", lines=lineas), cid, commit=True)
    with pytest.raises(ValueError, match="referencia"):
        s.create_journal_entry_with_lines(esquema.JournalEntryWithLinesCreate(
            entry_date=fecha, description="Duplicado", reference="CAL-MANUAL", lines=lineas), cid)
    resultado = s.post_journal_entry(asiento.id, cid, commit=True)
    assert resultado["treasury_sync_count"] == 1
    db_session.refresh(caja)
    assert caja.current_balance == 600
    assert s.get_journal_entry_lines_detail(asiento.id, cid)
    assert s.get_journal_entries(cid)
    assert s.get_trial_balance(cid)
    assert s.get_libro_mayor(cid, account_code="111001")
    assert s.get_libro_ventas(cid)
    assert s.get_libro_compras(cid)
    assert s.get_declaracion_iva(cid)
    assert s.get_reporte_retenciones(cid)
    assert s.get_reporte_egresos(cid)
    assert s.get_reporte_ingresos(cid)
    assert s.get_reporte_patrimonio(cid)
    assert s.get_estado_resultados(cid)
    assert s.get_balance_general(cid)
    reverso = s.reverse_journal_entry(asiento.id, cid, commit=True)
    assert reverso.is_posted
    assert sum(l.debit_amount for l in reverso.lines) == 100
    with pytest.raises(ValueError):
        s.post_journal_entry(asiento.id, cid)


@pytest.mark.parametrize("final,esperado", [("BOUNCED", 295), ("VOIDED", 300), ("CLEARED", 250)])
def test_ciclo_cheque(db_session, auxiliares, final, esperado):
    cid, _, banco, _, _ = auxiliares
    s = TreasuryService(db_session)
    cheque = s.issue_check(treasury.CheckRegisterCreate(
        bank_account_id=banco.id, check_number="CHK-01", payee="Proveedor", amount=50,
        issue_date=datetime.now(timezone.utc)), cid)
    assert banco.current_balance == 250
    if final != "VOIDED":
        s.update_check_status(cheque.id, "DELIVERED", cid)
    s.update_check_status(cheque.id, final, cid, bounce_fee=Decimal(5))
    db_session.refresh(banco)
    assert banco.current_balance == esperado
    assert s.get_checks(cid, banco.id, final)
    with pytest.raises(ValueError):
        s.update_check_status(cheque.id, "ISSUED", cid)


def test_conciliacion_ajustes(db_session, auxiliares):
    cid, _, banco, _, _ = auxiliares
    s = TreasuryService(db_session)
    recon = s.create_reconciliation(treasury.BankReconciliationCreate(
        bank_account_id=banco.id, statement_date=datetime.now(timezone.utc),
        statement_balance=Decimal(295)), cid)
    recon.bank_fees_not_recorded = Decimal(10)
    recon.interest_not_recorded = Decimal(5)
    db_session.commit()
    resultado = s.complete_reconciliation(recon.id, cid)
    db_session.refresh(banco)
    assert banco.current_balance == 295
    assert resultado.status == "COMPLETED"


def test_catalogos_y_actualizaciones(db_session, test_company, chart_of_accounts):
    from app.schemas import accounting as esquema
    from app.schemas.repair import TechnicianCreate
    cid = test_company.id
    cont = AccountingService(db_session)
    cuenta = cont.create_chart_of_accounts(esquema.ChartOfAccountsCreate(
        code="999901", name="Prueba", account_type="ASSET"), cid, commit=True)
    cuenta = cont.update_chart_of_accounts(cuenta.id, esquema.ChartOfAccountsCreate(
        code="999901", name="Auxiliar", account_type="ASSET"), cid, commit=True)
    assert cuenta.name == "Auxiliar"
    assert cont.get_chart_of_accounts(cid)
    assert cont.delete_chart_of_accounts(cuenta.id, cid, commit=True)
    taller = RepairService(db_session)
    tecnico = taller.create_technician(TechnicianCreate(
        employee_id="T-01", first_name="Ana", last_name="Pérez"), cid, commit=True)
    assert taller.get_technician_by_id(tecnico.id, cid)
    assert isinstance(taller.get_technicians(cid), list)
    assert taller.delete_technician(tecnico.id, cid, commit=True)


def test_respaldos_archivos_y_validacion(tmp_path, monkeypatch):
    import zipfile
    from types import SimpleNamespace
    from app.services.backup_service import BackupService
    monkeypatch.chdir(tmp_path)
    servicio = BackupService()
    servicio.uploads_dir = tmp_path / "uploads"
    servicio.uploads_dir.mkdir()
    (servicio.uploads_dir / "soporte.txt").write_text("evidencia")

    def ejecutar(args, **kwargs):
        if args[0] == "pg_dump":
            from pathlib import Path
            Path(args[args.index("-f") + 1]).write_text("SELECT 1;")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("app.services.backup_service.subprocess.run", ejecutar)
    nombre = servicio.create_backup()
    assert servicio.list_backups()[0]["filename"] == nombre
    assert servicio.get_backup_path(nombre).exists()
    assert servicio.restore_backup(nombre)
    assert (servicio.uploads_dir / "soporte.txt").read_text() == "evidencia"
    with zipfile.ZipFile(servicio.backup_dir / "inseguro.zip", "w") as archivo:
        archivo.writestr("../escape", "x")
    with pytest.raises(ValueError, match="insegura"):
        servicio.restore_backup("inseguro.zip")
    with pytest.raises(ValueError):
        servicio.get_backup_path("archivo.txt")
    assert servicio.delete_backup("inseguro.zip")
    assert servicio.cleanup_old_backups(keep_last=0) == 1


def test_api_catalogos_tesoreria_y_taller(client, auth_headers, auxiliares):
    cid, caja, banco, _, codigo = auxiliares
    def llamada(metodo, ruta, datos=None, esperado=200):
        respuesta = client.request(metodo, "/api/v1/" + ruta, params={"company_id": cid},
                                  headers=auth_headers, json=datos)
        assert respuesta.status_code == esperado, (ruta, respuesta.text)
        return respuesta.json() if respuesta.content else None

    tercero = llamada("POST", "partners/", {"name": "Proveedor", "partner_type": "SUPPLIER"}, 201)
    llamada("GET", f"partners/{tercero['id']}")
    llamada("PUT", f"partners/{tercero['id']}", {"name": "Proveedor actualizado", "partner_type": "SUPPLIER"})
    producto = llamada("POST", "inventory/", {"sku": "API-1", "name": "Pieza", "purchase_price": 60,
        "sale_price": 100, "stock_level": 0, "skip_initial_stock_purchase": True}, 201)
    llamada("GET", f"inventory/{producto['id']}")
    llamada("PUT", f"inventory/{producto['id']}", {"sku": "API-1", "name": "Pieza nueva",
        "purchase_price": 60, "sale_price": 100, "skip_initial_stock_purchase": True})
    lote = llamada("POST", "inventory/bulk", {"sku": "SER", "name": "Serie", "purchase_price": 0,
        "sale_price": 100, "barcodes": ["SER1", "SER2"], "skip_initial_stock_purchase": True}, 200)
    assert len(lote) == 2
    tecnico = llamada("POST", "repair/technicians/", {"employee_id": "API-T", "first_name": "Ana", "last_name": "Pérez"}, 201)
    assert isinstance(llamada("GET", "repair/technicians/"), list)
    llamada("GET", f"repair/technicians/{tecnico['id']}")
    llamada("PUT", f"repair/technicians/{tecnico['id']}", {"employee_id": "API-T", "first_name": "Ana", "last_name": "Pérez", "specialty": "Móviles"})
    orden = llamada("POST", "repair/simple/", {"partner_id": tercero["id"], "issue_date": datetime.now(timezone.utc).isoformat(),
        "problem_description": "Diagnóstico", "device_type": "Teléfono", "serial_number": "SER-1"}, 201)
    llamada("GET", f"repair/{orden['id']}")
    llamada("PUT", f"repair/{orden['id']}", {"status": "DIAGNOSIS"})
    llamada("DELETE", f"repair/technicians/{tecnico['id']}", esperado=204)
    cuenta = llamada("POST", "treasury/cash-accounts/", {"name": "Caja API", "linked_account_id": codigo("111001")}, 201)
    llamada("GET", f"treasury/cash-accounts/{cuenta['id']}")
    llamada("PUT", f"treasury/cash-accounts/{cuenta['id']}", {"name": "Caja editada"})
    llamada("DELETE", f"treasury/cash-accounts/{cuenta['id']}", esperado=204)
    llamada("GET", f"treasury/bank-accounts/{banco.id}/transactions/")
    llamada("GET", f"treasury/cash-accounts/{caja.id}/transactions/")


def test_ciclo_garantia_y_orden(db_session, test_company):
    from app.schemas import repair as esquema
    cid = test_company.id
    cliente = Partner(name="Cliente", company_id=cid, partner_type="CUSTOMER")
    db_session.add(cliente)
    db_session.commit()
    s = RepairService(db_session)
    ahora = datetime.now(timezone.utc)
    orden = s.create_repair_order_simple(esquema.RepairOrderSimpleCreate(
        partner_id=cliente.id, issue_date=ahora, problem_description="No enciende",
        device_type="Teléfono", serial_number="SER-G"), cid, commit=True)
    assert s.get_repair_order_with_items(orden.id, cid)
    item = s.create_repair_item(esquema.RepairItemCreate(
        description="Diagnóstico", item_type="LABOR", unit_cost=100, line_total=100), orden.id, cid, commit=True)
    assert s.delete_repair_item(item.id, orden.id, cid, commit=True)
    s.update_repair_order(orden.id, esquema.RepairOrderUpdate(status="DIAGNOSIS"), cid, commit=True)
    garantia = s.create_warranty(esquema.WarrantyCreate(
        repair_order_id=orden.id, start_date=ahora, end_date=ahora + timedelta(days=30)), cid, commit=True)
    assert s.get_warranty_by_id(garantia.id, cid)
    assert s.get_warranties_by_repair_order(orden.id, cid)
    assert s.get_warranties(cid, status_filter="ACTIVE")
    reclamacion = s.file_warranty_claim(garantia.id, cid, esquema.WarrantyClaim(
        claim_description="Reincidencia"), commit=True)
    assert reclamacion.status == "CLAIMED"
    s.update_warranty_status(garantia.id, cid, "VOID", commit=True)
    assert s.delete_warranty(garantia.id, cid, commit=True)
    assert s.apply_warranty(orden.id, cid, commit=True).total_amount == 0
    assert s.cancel_repair_order(orden.id, cid, commit=True).status == "CANCELLED"


def test_api_monedero_y_movimientos(client, auth_headers, auxiliares):
    cid, caja, _, _, _ = auxiliares
    def llamar(metodo, ruta, params=None, datos=None, estado=200):
        res = client.request(metodo, "/api/v1/" + ruta, params={"company_id": cid, **(params or {})},
                             headers=auth_headers, json=datos)
        assert res.status_code == estado, (ruta, res.text)
        return res.json() if res.content else None
    wallet = llamar("POST", "wallet/", {"company_id": cid}, {"currency": "COP"}, 201)
    ident = wallet["id"]
    llamar("GET", f"wallet/{ident}")
    par = {"amount": 20, "description": "Anticipo", "account_type": "CASH", "account_id": caja.id}
    llamar("POST", f"wallet/{ident}/deposit", par, estado=201)
    llamar("POST", f"wallet/{ident}/withdraw", {**par, "amount": 10}, estado=201)
    assert len(llamar("GET", f"wallet/{ident}/transactions")) == 2
    llamar("POST", f"wallet/{ident}/loyalty/add", {"points": 10})
    llamar("POST", f"wallet/{ident}/loyalty/redeem", {"points": 3})
    assert llamar("GET", f"wallet/{ident}/loyalty/summary")["loyalty_points"] == 7


def test_api_conciliacion_y_cheque(client, auth_headers, auxiliares):
    cid, _, banco, _, _ = auxiliares
    def llamar(metodo, ruta, datos=None, estado=200):
        res = client.request(metodo, "/api/v1/treasury/" + ruta, params={"company_id": cid},
                             headers=auth_headers, json=datos)
        assert res.status_code == estado, (ruta, res.text)
        return res.json() if res.content else None
    fecha = datetime.now(timezone.utc).isoformat()
    cheque = llamar("POST", "checks/", {"bank_account_id": banco.id, "check_number": "API-1",
        "payee": "Proveedor", "amount": 20, "issue_date": fecha}, 201)
    llamar("PUT", f"checks/{cheque['id']}/status/", {"status": "DELIVERED"})
    llamar("PUT", f"checks/{cheque['id']}/status/", {"status": "CLEARED"})
    recon = llamar("POST", "reconciliations/", {"bank_account_id": banco.id,
        "statement_date": fecha, "statement_balance": 280}, 201)
    llamar("GET", f"reconciliations/{recon['id']}/")
    llamar("POST", f"reconciliations/{recon['id']}/outstanding/", {
        "item_type": "OUTSTANDING_DEPOSIT", "amount": 5, "description": "Depósito en tránsito"}, 201)
    llamar("POST", f"reconciliations/{recon['id']}/complete/")


from test_spec001_flujos import negocio
from test_spec001_fase2 import sale


def test_reportes_con_ventas_y_compras(negocio):
    from app.schemas.purchase import PurchaseWithItemsCreate, PurchasePaymentCreate
    n = negocio
    _, factura = sale(n)
    assert factura.id
    compras = PurchaseService(n.db)
    ahora = datetime.now(timezone.utc)
    compra = compras.create_purchase(PurchaseWithItemsCreate(
        purchase_number="CAL-P1", partner_id=n.proveedor.id, purchase_date=ahora,
        due_date=ahora + timedelta(days=3), payment_method="CREDIT", status="ISSUED",
        items=[dict(description="Servicio externo", quantity=1, unit_price=100, line_total=100)]
    ), n.cid, commit=True)
    pendientes = compras.get_accounts_payable(n.cid)
    assert pendientes["summary"]["total_pending"] == 100
    assert compras.get_statistics(n.cid).total_purchases == 1
    assert compras.calculate_balance_due(compra.id, n.cid) == 100
    assert n.cont.get_libro_ventas(n.cid)
    assert n.cont.get_libro_compras(n.cid)
    assert n.cont.get_declaracion_iva(n.cid)
    assert n.cont.get_reporte_egresos(n.cid)
    assert n.cont.get_reporte_ingresos(n.cid)
    assert n.cont.get_reporte_patrimonio(n.cid)
    compras.register_payment(compra.id, PurchasePaymentCreate(payment_method="CASH",
        amount=100, payment_account_id=n.caja.id), n.cid, commit=True)
    assert compras.get_accounts_payable(n.cid)["summary"]["total_pending"] == 0
    assert compras.get_statistics(n.cid).paid_amount == 100


def test_rangos_dian_y_bitacora(db_session, test_company):
    from datetime import date
    from app.schemas.dian_billing import DianBillingRangeCreate
    from app.services.dian_billing_range_service import DianBillingRangeService
    from app.core.audit import audit_action, log_audit, log_security_event
    cid = test_company.id
    s = DianBillingRangeService(db_session)
    rango = DianBillingRangeCreate(resolution="123", prefix="FV", from_number=1, to_number=2,
        approval_date=date(2026, 1, 1), expiration_date=date(2027, 1, 1))
    creado = s.create_range(rango, cid, commit=True)
    assert s.get_ranges(cid) and s.get_active_ranges(cid)
    assert s.get_next_number(cid, "FV") == 1
    assert s.validate_range_available(cid, "FV", 2)
    assert not s.validate_range_available(cid, "FV", 3)
    assert s.update_range(creado.id, rango, cid, commit=True)
    assert s.consume_number(creado.id, cid, commit=True)
    assert s.consume_number(creado.id, cid, commit=True)
    assert not s.consume_number(creado.id, cid, commit=True)
    assert s.get_next_number(cid, "FV") is None
    log_audit(db_session, None, cid, "UPDATE", "Rango", creado.id, {"a": 1}, {"a": 2})
    db_session.commit()
    log_security_event(1, "PRUEBA", "Evento sintético")

    @audit_action("prueba")
    def operacion(falla=False):
        if falla:
            raise ValueError("fallo")
        return 1
    assert operacion() == 1
    with pytest.raises(ValueError):
        operacion(True)

    import asyncio
    @audit_action("prueba")
    async def operacion_async(falla=False):
        if falla:
            raise ValueError("fallo")
        return 2
    assert asyncio.run(operacion_async()) == 2
    with pytest.raises(ValueError):
        asyncio.run(operacion_async(True))


def test_api_compras_y_ventas(client, auth_headers, negocio):
    n = negocio
    def llamar(metodo, ruta, datos=None, params=None, estado=200):
        res = client.request(metodo, "/api/v1/" + ruta,
            params={"company_id": n.cid, **(params or {})}, headers=auth_headers, json=datos)
        assert res.status_code == estado, (ruta, res.text)
        return res.json() if res.content else None
    fecha = datetime.now(timezone.utc).isoformat()
    compra = llamar("POST", "purchases/", {
        "purchase_number": "API-P1", "partner_id": n.proveedor.id, "purchase_date": fecha,
        "payment_method": "CREDIT", "status": "ISSUED",
        "items": [{"description": "Servicio", "quantity": 1, "unit_price": 100, "line_total": 100}]
    }, estado=201)
    llamar("GET", f"purchases/{compra['id']}")
    llamar("GET", f"purchases/{compra['id']}/balance")
    llamar("POST", f"purchases/{compra['id']}/pay", {
        "payment_method": "CASH", "amount": 100, "payment_account_id": n.caja.id})
    llamar("POST", f"purchases/{compra['id']}/cancel", params={"refund": True})
    factura = llamar("POST", "invoicing/with-items/", {
        "partner_id": n.cliente.id, "invoice_type": "SALE", "issue_date": fecha,
        "status": "ISSUED", "total_amount": 100,
        "items": [{"description": "Servicio", "quantity": 1, "unit_price": 100,
                   "tax_rate": 0, "tax_amount": 0, "line_total": 100}]
    }, estado=201)
    llamar("GET", f"invoicing/{factura['id']}")
    llamar("POST", f"invoicing/{factura['id']}/pay", {
        "payment_method": "CASH", "payment_account_id": n.caja.id, "amount_paid": 100})
    llamar("POST", f"invoicing/{factura['id']}/cancel", params={"refund": True})
    res = client.post("/api/v1/purchases/extract-from-pdf", params={"company_id": n.cid},
                      headers=auth_headers, files={"file": ("factura.txt", b"texto")})
    assert res.status_code == 400


def test_api_asientos_y_tesoreria(client, auth_headers, auxiliares):
    cid, caja, banco, _, codigo = auxiliares
    def llamar(metodo, ruta, datos=None, estado=200):
        res = client.request(metodo, "/api/v1/" + ruta, params={"company_id": cid, **(datos if ruta.endswith(("/fee/", "/interest/")) else {})},
                             headers=auth_headers, json=None if ruta.endswith(("/fee/", "/interest/")) else datos)
        assert res.status_code == estado, (ruta, res.text)
        return res.json() if res.content else None
    cuenta = llamar("POST", "accounting/chart-of-accounts/", {
        "code": "999902", "name": "Auxiliar", "account_type": "ASSET"}, 201)
    llamar("GET", f"accounting/chart-of-accounts/{cuenta['id']}")
    llamar("PUT", f"accounting/chart-of-accounts/{cuenta['id']}", {
        "code": "999902", "name": "Auxiliar editado", "account_type": "ASSET"})
    llamar("DELETE", f"accounting/chart-of-accounts/{cuenta['id']}", estado=204)
    asiento = llamar("POST", "accounting/journal-entries/with-lines/", {
        "entry_date": datetime.now(timezone.utc).isoformat(), "description": "Aporte",
        "reference": "API-ENTRY", "lines": [{"account_id": codigo("111001"), "debit_amount": 20},
        {"account_id": codigo("3100"), "credit_amount": 20}]}, 201)
    llamar("GET", f"accounting/journal-entries/{asiento['id']}")
    llamar("GET", f"accounting/journal-entries/{asiento['id']}/lines")
    llamar("POST", f"accounting/journal-entries/{asiento['id']}/post/")
    par = {"account_type": "CASH", "account_id": caja.id, "amount": 10,
           "description": "Movimiento", "reference": "API-MOV", "contra_account_id": codigo("3100")}
    llamar("POST", "treasury/deposit/", par, 201)
    llamar("POST", "treasury/withdraw/", par, 201)
    llamar("POST", f"treasury/bank-accounts/{banco.id}/fee/", {
        "amount": 2, "description": "Comisión", "reference": "API-FEE"}, 201)
    llamar("POST", f"treasury/bank-accounts/{banco.id}/interest/", {
        "amount": 3, "description": "Interés", "reference": "API-INT"}, 201)


def test_empresa_rangos_y_logo(client, auth_headers, test_company, tmp_path, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    cid = test_company.id
    base = f"/api/v1/companies/{cid}"
    assert client.get("/api/v1/companies/", headers=auth_headers).status_code == 200
    assert client.get(base, headers=auth_headers).status_code == 200
    assert client.put(base, headers={**auth_headers, "If-Match": '"1"', "X-Motivo": "Correcci%C3%B3n de prueba"}, json={"name": "Empresa actualizada", "nit": test_company.nit, "dv": test_company.dv, "legal_representative": test_company.legal_representative, "fecha_inicio_actividades": "2024-01-01"}).status_code == 200
    assert client.post(base + "/logo", headers=auth_headers,
                       files={"file": ("x.txt", b"texto", "text/plain")}).status_code == 400
    logo = client.post(base + "/logo", headers={**auth_headers, "If-Match": '"2"'},
                       files={"file": ("logo.png", b"imagen de prueba", "image/png")})
    assert logo.status_code == 200 and logo.json()["logo_url"].endswith(".png")
    datos = {"resolution": "123", "prefix": "FV", "from_number": 1, "to_number": 2,
             "approval_date": "2026-01-01", "expiration_date": "2027-01-01"}
    respuesta = client.post(base + "/billing-ranges/", headers=auth_headers, json=datos)
    assert respuesta.status_code == 201
    rid = respuesta.json()["id"]
    assert client.get(base + "/billing-ranges/", headers=auth_headers, params={"active": True}).json()
    assert client.get(base + "/billing-ranges/next-number/", headers=auth_headers,
                      params={"prefix": "FV"}).json()["next_number"] == 1
    assert client.post(base + f"/billing-ranges/{rid}/consume/", headers=auth_headers).status_code == 200
    assert client.get(base + "/billing-ranges/next-number/", headers=auth_headers,
                      params={"prefix": "NO"}).status_code == 404


def test_permisos_y_bitacora_admin(client, platform_admin_headers, test_user):
    headers = platform_admin_headers
    assert client.get("/api/v1/admin/permissions/", headers=headers).status_code == 200
    res = client.post("/api/v1/admin/permissions/", headers=headers,
                      params={"name": "calidad:read", "module": "calidad", "action": "read"})
    assert res.status_code == 201
    pid = res.json()["id"]
    ruta = f"/api/v1/admin/users/{test_user.id}/permissions"
    assert client.post(ruta + f"/{pid}", headers=headers).status_code == 200
    assert client.get(ruta + "/", headers=headers).status_code == 200
    assert client.delete(ruta + f"/{pid}", headers=headers).status_code == 200
    assert client.get("/api/v1/admin/audit-logs/", headers=headers,
                      params={"user_id": test_user.id, "action": "UPDATE"}).status_code == 200


def test_programador_respaldo_y_pruebas_vencidas(db_session, test_company, monkeypatch):
    from app.core import scheduler as tareas
    from types import SimpleNamespace
    from app.models.sql.company import Company
    test_company.is_trial = True
    test_company.created_at = datetime.now(timezone.utc) - timedelta(days=90)
    db_session.commit()
    # La tarea cierra su sesión, por eso se usa una sesión dedicada.
    from conftest import TestingSessionLocal
    monkeypatch.setattr("app.core.database.SessionLocal", TestingSessionLocal)
    tareas.check_trial_expirations()
    db_session.expire_all()
    assert not db_session.get(Company, test_company.id).is_active
    llamadas = []
    class Respaldo:
        def create_backup(self):
            llamadas.append("crear")
            return "copia.zip"
        def upload_to_s3(self, nombre):
            llamadas.append(nombre)
            return True
        def cleanup_old_backups(self, keep_last):
            llamadas.append(keep_last)
            return 1
    monkeypatch.setattr(tareas, "BackupService", Respaldo)
    tareas.scheduled_backup()
    assert llamadas == ["crear", "copia.zip", 7]


def test_api_orden_con_conceptos_y_garantia(client, auth_headers, negocio):
    n = negocio
    def llamar(metodo, ruta, datos=None, estado=200):
        res = client.request(metodo, "/api/v1/repair/" + ruta, params={"company_id": n.cid},
                             headers=auth_headers, json=datos)
        assert res.status_code == estado, (ruta, res.text)
        return res.json() if res.content else None
    orden = llamar("POST", "with-items/", {
        "partner_id": n.cliente.id, "issue_date": datetime.now(timezone.utc).isoformat(),
        "problem_description": "Reparación", "items": [
            {"description": "Mano de obra", "item_type": "LABOR", "unit_cost": 80, "line_total": 80},
            {"description": "Pieza", "item_type": "PART", "unit_cost": 20, "line_total": 20},
            {"description": "Custodia", "item_type": "CUSTODY", "line_total": 0}]}, 201)
    assert Decimal(str(orden["total_amount"])) == 100
    llamar("GET", f"{orden['id']}")
    ahora = datetime.now(timezone.utc)
    garantia = llamar("POST", "warranties/", {"repair_order_id": orden["id"],
        "start_date": ahora.isoformat(), "end_date": (ahora + timedelta(days=30)).isoformat()}, 201)
    llamar("GET", f"warranties/{garantia['id']}")
    llamar("POST", f"warranties/{garantia['id']}/claim/", {"claim_description": "Revisión"})
    respuesta = client.put(f"/api/v1/repair/warranties/{garantia['id']}/status/",
        params={"company_id": n.cid, "new_status": "VOID"}, headers=auth_headers)
    assert respuesta.status_code == 200, respuesta.text
    llamar("DELETE", f"warranties/{garantia['id']}", estado=204)


def test_inventario_api_movimientos(client, auth_headers, test_company, db_session):
    cid = test_company.id
    def llamar(metodo, ruta, datos=None, extra=None, estado=200):
        res = client.request(metodo, "/api/v1/inventory/" + ruta,
            params={"company_id": cid, **(extra or {})}, headers=auth_headers, json=datos)
        assert res.status_code == estado, (ruta, res.text)
        return res.json() if res.content else None
    p = llamar("POST", "", {"sku": "K1", "barcode": "77001", "name": "Pieza",
        "purchase_price": 60, "sale_price": 100, "skip_initial_stock_purchase": True}, estado=201)
    ident = p["id"]
    assert llamar("GET", "barcode/77001")["id"] == ident
    llamar("PATCH", f"{ident}/stock", extra={"adjustment": 5})
    assert llamar("GET", f"{ident}/check-stock", extra={"quantity": 4})["available"]
    llamar("POST", f"{ident}/deduct-stock", extra={"quantity": 2})
    llamar("POST", f"{ident}/deduct-stock", extra={"quantity": 10}, estado=400)
    llamar("DELETE", str(ident), estado=204)
    db_session.expire_all()
    producto = db_session.get(Product, ident)
    assert producto is not None and not producto.is_active
    from app.models.sql.inventory_movement import InventoryMovement
    assert db_session.query(InventoryMovement).filter_by(product_id=ident).count() == 2

    libre = llamar("POST", "", {"sku": "K2", "name": "Sin historial",
        "purchase_price": 0, "sale_price": 0, "skip_initial_stock_purchase": True}, estado=201)
    llamar("DELETE", str(libre["id"]), estado=204)
    db_session.expire_all()
    assert db_session.get(Product, libre["id"]) is None


def test_permisos_y_numeracion(db_session, test_company, test_user):
    from app.services.permission_service import (
        seed_permissions, assign_role_permissions, assign_all_permissions_to_user, backfill_permissions
    )
    from app.services.invoicing_service import InvoicingService
    from app.models.sql.user import User
    permisos = seed_permissions(db_session)
    assert any(p.name == "accounting_audit:close" for p in permisos)
    usuario = User(email="tec@prueba.co", username="tec", hashed_password="sin-acceso",
                   full_name="Técnico Prueba", role="TECNICO", company_id=test_company.id)
    db_session.add(usuario)
    db_session.commit()
    assert assign_role_permissions(db_session, usuario) > 0
    assert all(not p.name.startswith("accounting_audit:") for p in usuario.permissions)
    assert assign_all_permissions_to_user(db_session, usuario) > 0
    assert backfill_permissions(db_session) == {}
    s = InvoicingService(db_session)
    assert s.generate_invoice_number(test_company.id) != s.generate_invoice_number(test_company.id)
    db_session.commit()
    with pytest.raises(ValueError, match="deprecated"):
        s.create_invoice(None, test_company.id)


def test_respaldo_remoto_simulado(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.core.config import settings
    from app.services.backup_service import BackupService
    import boto3
    monkeypatch.chdir(tmp_path)
    s = BackupService()
    (s.backup_dir / "copia.zip").write_bytes(b"prueba")
    monkeypatch.setattr(settings, "BACKUP_S3_BUCKET", "pruebas")
    llamadas = []
    cliente = SimpleNamespace(upload_file=lambda *args: llamadas.append(args))
    monkeypatch.setattr(boto3, "client", lambda *a, **kw: cliente)
    assert s.upload_to_s3("copia.zip")
    assert llamadas[0][1:] == ("pruebas", "backups/copia.zip")
    def falla(*args):
        raise OSError("sin conexión")
    cliente.upload_file = falla
    assert not s.upload_to_s3("copia.zip")


def test_ciclo_usuario_admin_y_rechazos(client, platform_admin_headers, auth_headers, test_company):
    h = platform_admin_headers
    base = "/api/v1/admin/users/"
    datos = {"email": "calidad@prueba.co", "username": "calidad", "full_name": "Usuario Calidad",
             "password": "Prueba@1234", "role": "TECNICO", "company_id": test_company.id}
    res = client.post(base, headers=h, json=datos)
    assert res.status_code == 201, res.text
    ident = res.json()["id"]
    assert client.post(base, headers=h, json=datos).status_code == 400
    assert client.get(base, headers=h).status_code == 200
    assert client.get(base + str(ident), headers=h).status_code == 200
    res = client.put(base + str(ident), headers=h, json={
        **datos, "full_name": "Calidad actualizada", "password": "OtraClave@1234"})
    assert res.status_code == 200, res.text
    assert client.patch(base + f"{ident}/toggle-active", headers=h).status_code == 200
    assert client.post(base + f"{ident}/reset-password/", headers=h,
                       json={"new_password": "NuevaClave@1234"}).status_code == 200
    assert client.delete(base + str(ident), headers=h).status_code == 204


def test_api_items_y_cancelacion_taller(client, auth_headers, negocio):
    n = negocio
    base = "/api/v1/repair/"
    params = {"company_id": n.cid}
    res = client.post(base + "simple/", params=params, headers=auth_headers, json={
        "partner_id": n.cliente.id, "issue_date": datetime.now(timezone.utc).isoformat(),
        "problem_description": "Revisión"})
    assert res.status_code == 201, res.text
    ident = res.json()["id"]
    res = client.post(base + f"{ident}/items/", params=params, headers=auth_headers, json={
        "description": "Diagnóstico", "item_type": "LABOR", "unit_cost": 20, "line_total": 20})
    assert res.status_code == 200, res.text
    item = res.json()["id"]
    assert client.delete(base + f"{ident}/items/{item}", params=params, headers=auth_headers).status_code == 204
    assert client.post(base + f"{ident}/cancel", params=params, headers=auth_headers).status_code == 200


def test_lista_tecnicos_conserva_identificadores_de_usuario(db_session, test_company):
    from app.models.sql.user import User
    tecnico = User(email="tecnico-lista@prueba.co", username="tecnico-lista", full_name="Ana Pérez",
                   hashed_password="sin-acceso", role="TECNICO", company_id=test_company.id, is_active=True)
    db_session.add(tecnico)
    db_session.commit()
    encontrados = RepairService(db_session).get_technicians(test_company.id)
    assert encontrados[0]["id"] == tecnico.id
    assert encontrados[0]["first_name"] == "Ana"
