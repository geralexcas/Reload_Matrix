"""T38. Referencias de conciliación calculadas a mano para tres modalidades."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.models.sql.accounting.bank_reconciliation import BankReconciliation
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.accounting.journal_entry_line import JournalEntryLine
from app.models.sql.accounting.treasury_transaction import TreasuryTransaction
from app.models.sql.accounting_audit import AuditFinding, AuditObservation, AuditResult, AuditRun
from app.models.sql.accounting_events import FiscalPolicy, PeriodClosure
from app.models.sql.fiscal_period import FiscalPeriod
from app.models.sql.inventory import Product
from app.models.sql.inventory_movement import InventoryMovement, InventoryMovementType
from app.models.sql.repair import RepairItem, RepairOrder
from app.models.sql.wallet import Wallet
from app.schemas.invoicing import InvoiceWithItemsCreate
from app.schemas.purchase import PurchaseWithItemsCreate
from app.services import accounting_audit as auditoria
from app.services.document_ledger import post
from app.services.fiscal_rules import local_day
from app.services.invoicing_service import InvoicingService
from app.services.purchase_service import PurchaseService
from app.services.repair_service import RepairService
from app.services.wallet_service import WalletService
from test_spec001_flujos import negocio  # noqa: F401


def ejecutar(n, periodo, corte, clave):
    db = n.db
    corrida = auditoria.enqueue(db, n.cid, periodo.id, corte, clave)
    auditoria.execute(db, n.cid, corrida.id)
    db.commit()
    assert corrida.state == "complete"
    estados = {
        resultado.control: resultado.state
        for resultado in db.query(AuditResult).filter_by(run_id=corrida.id)
    }
    observaciones = (
        db.query(AuditFinding, AuditObservation)
        .join(AuditObservation, AuditObservation.finding_id == AuditFinding.id)
        .filter(AuditObservation.run_id == corrida.id)
        .all()
    )
    diferencias = {
        (hallazgo.control, hallazgo.dimension): tuple(
            Decimal(observacion.evidence[campo])
            for campo in ("expected", "observed", "difference")
        )
        for hallazgo, observacion in observaciones
        if observacion.evidence.get("severity") == "critical"
    }
    alertas = {
        (hallazgo.control, hallazgo.dimension)
        for hallazgo, observacion in observaciones
        if observacion.evidence.get("severity") == "warning"
    }
    return estados, diferencias, alertas


@pytest.mark.parametrize("negocio", ["comercio", "servicios", "taller"], indirect=True)
def test_piloto_conciliacion_manual(negocio, test_user):
    n = negocio
    db, cid = n.db, n.cid
    modalidad = test_user.company.name
    usa_inventario = modalidad != "servicios"
    es_taller = modalidad == "taller"
    periodo = db.query(FiscalPeriod).filter_by(company_id=cid).one()
    momento = datetime.now(timezone.utc)
    corte = local_day(momento)
    db.add(FiscalPolicy(
        company_id=cid, concept="RETENCIONES", approved_by=test_user.id,
        starts=corte - timedelta(days=1), source="Política sintética T38",
        parameters={"agente": True, "reglas": [{
            "concepto": "BIENES", "terceros": [n.proveedor.id],
            "base": "subtotal", "min_uvt": 0, "cuenta": "2110", "tarifa": "0.02",
        }]},
    ))
    db.add(FiscalPolicy(
        company_id=cid, concept="UVT", approved_by=test_user.id,
        starts=corte - timedelta(days=1), source="Valor sintético T38",
        parameters={"valor": 100},
    ))
    banco = BankReconciliation(
        company_id=cid, bank_account_id=n.banco.id, statement_date=momento,
        statement_balance=300, system_balance=300, adjusted_balance=300, status="COMPLETED",
    )
    billetera = Wallet(company_id=cid, partner_id=n.cliente.id, balance=0)
    db.add_all([banco, billetera])
    db.flush()
    WalletService(db).deposit(
        billetera.id, Decimal("25"), "Anticipo", cid, account_type="CASH",
        account_id=n.caja.id,
    )
    producto = None
    if usa_inventario:
        producto = Product(
            company_id=cid, sku="T38-P", name="Unidad de prueba", stock_level=10,
            purchase_price=60, sale_price=100,
        )
        db.add(producto)
        db.flush()
        db.add(InventoryMovement(
            company_id=cid, product_id=producto.id, quantity=10,
            movement_type=InventoryMovementType.ADD, reference_type="INITIAL",
        ))
        post(db, cid, "T38-APERTURA-INVENTARIO", [("1140", 600), ("3100", -600)])
    compra = PurchaseService(db).create_purchase(
        PurchaseWithItemsCreate(
            partner_id=n.proveedor.id, purchase_number="T38-COMPRA",
            status="ISSUED", payment_method="CREDIT", items=[{
                "description": "Gasto de prueba", "quantity": 1, "unit_price": 100,
                "tax_rate": 19, "tax_amount": 19, "line_total": 119,
            }],
        ), cid, commit=True,
    )
    orden = parte = None
    if es_taller:
        orden = RepairOrder(
            company_id=cid, partner_id=n.cliente.id, order_number="T38-ORDEN",
            status="READY", issue_date=momento,
        )
        parte = RepairItem(
            description="Repuesto", item_type="PART", product_id=producto.id,
            quantity=1, unit_cost=100, tax_rate=19, serial_number="T38-SERIE",
        )
        orden.items.append(parte)
        db.add(orden)
        db.flush()
        taller = RepairService(db)
        taller.consume_part(orden.id, parte.id, cid)
        venta = taller.create_invoice_from_repair(orden.id, cid, commit=True)
    else:
        venta = InvoicingService(db).create_invoice_with_items(
            InvoiceWithItemsCreate(
                invoice_type="SALE", issue_date=momento, status="ISSUED",
                partner_id=n.cliente.id, total_amount=119, items=[{
                    "description": "Venta piloto", "quantity": 1, "unit_price": 100,
                    "tax_rate": 19, "tax_amount": 19, "line_total": 119,
                    "product_id": producto.id if producto else None,
                }],
            ), cid,
        )

    # Importes calculados a partir de los comprobantes fuente y el mayor manual.
    assert n.caja.current_balance == 500 + 25
    assert n.banco.current_balance == 300
    assert venta.balance_due == 100 + 19
    assert Decimal(compra.ledger["due"]) == 100 + 19 - 2
    if producto:
        assert producto.stock_level == 10 - 1
    assert billetera.balance == 25
    assert sum(Decimal(r["amount"]) for r in compra.ledger["retentions"]) == 100 * Decimal("0.02")
    balance = n.cont.get_balance_general(cid, corte)
    assert balance["total_activos"] == 525 + 300 + 119 + (540 if producto else 0)
    assert balance["total_pasivos"] == 25 + 19 + 117 + 2 - 19
    assert balance["utilidad_ejercicio"] == 100 - 100 - (60 if producto else 0)
    assert balance["total_activos"] == balance["total_pasivos"] + balance["total_patrimonio"]
    db.commit()

    manual = {f"C{i:02}": "ok" for i in range(1, 13)}
    manual["C01"] = "warning"
    if not es_taller:
        manual["C10"] = "not_applicable"
    estados, diferencias, alertas = ejecutar(n, periodo, corte, "piloto-conciliado")
    assert estados == manual
    assert diferencias == {}
    assert alertas == {("C01", f"count:{n.caja.id}")}
    corrida = db.query(AuditRun).filter_by(request_key="piloto-conciliado").one()
    assert corrida.rules == "2"
    corrida.rules = "1"
    assert {"detail": "Se requiere una ejecución completa y vigente"} in auditoria.close_check(
        db, cid, periodo, corrida
    )
    corrida.rules = "2"

    # Alteraciones deliberadas de auxiliares o registros de importación.
    n.caja.current_balance += 5
    n.banco.current_balance += 7
    banco.adjusted_balance -= 3
    venta.balance_due -= 4
    compra.ledger = {**compra.ledger, "due": "124"}
    if producto:
        producto.stock_level += 1
    venta.items[0].tax_amount -= 2
    billetera.balance += 6
    if parte:
        parte.consumed_quantity += 1
    compra.ledger = {
        **compra.ledger,
        "retentions": [{**compra.ledger["retentions"][0], "amount": "3"}],
    }
    db.execute(update(JournalEntry).where(JournalEntry.company_id == cid).values(
        created_at=momento - timedelta(minutes=10)
    ))
    entrada = post(db, cid, "T38-IMPORTACION", [("1130", 10), ("3100", -10)])
    db.commit()
    db.execute(
        update(JournalEntryLine)
        .where(JournalEntryLine.journal_entry_id == entrada, JournalEntryLine.debit_amount > 0)
        .values(debit_amount=11)
    )
    db.add(PeriodClosure(
        company_id=cid, period_id=periodo.id, version=0,
        closed_by=test_user.id, closed_at=momento - timedelta(minutes=5),
    ))
    db.commit()
    estados, diferencias, _ = ejecutar(n, periodo, corte, "piloto-con-diferencias")
    referencia = {
        ("C01", f"operational-current:{n.caja.id}"): (525, 530, 5),
        ("C02", f"operational-current:{n.banco.id}"): (300, 307, 7),
        ("C02", f"statement:{n.banco.id}"): (297, 300, 3),
        ("C03", f"auxiliary:{venta.id}"): (119, 115, -4),
        ("C04", f"origin:{compra.id}"): (116, 117, 1),
        ("C04", f"document:{compra.id}"): (116, 117, 1),
        ("C04", f"auxiliary:{compra.id}"): (116, 124, 8),
        ("C06", "tax:True:2130"): (-17, -19, -2),
        ("C07", f"entry:{entrada}"): (11, 10, -1),
        ("C08", "balance"): (
            955 + (540 if producto else 0), 954 + (540 if producto else 0), -1,
        ),
        ("C09", f"wallet:{billetera.id}"): (25, 31, 6),
        ("C11", f"retention:{compra.id}:2110:BIENES:False"): (-3, -2, 1),
        ("C11", "withholding:2110"): (-3, -2, 1),
        ("C12", f"late:{entrada}"): (0, 1, 1),
    }
    if producto:
        referencia["C05", f"stock:{producto.id}"] = (9, 10, 1)
        referencia["C05", "inventory-ledger"] = (600, 540, -60)
    if parte:
        referencia["C10", f"parts:{parte.id}"] = (2, 1, -1)
    assert diferencias == referencia
    assert {c for c, estado in estados.items() if estado == "critical"} == {
        c for c, _ in referencia
    }

    # Una fuente histórica ausente conserva un hallazgo de cobertura, sin inventar saldo.
    venta.ledger = None
    db.delete(banco)
    db.commit()
    estados, _, alertas = ejecutar(n, periodo, corte, "piloto-sin-soportes")
    assert {c for c, estado in estados.items() if estado == "incomplete"} >= {
        "C03", "C05", "C06", "C11",
    }
    assert {("C02", f"statement:{n.banco.id}"), ("C03", f"document:{venta.id}")} <= alertas

    # El saldo actual incluye el abono de mañana. El corte de hoy debe excluirlo.
    n.caja.current_balance = 535
    n.db.add(TreasuryTransaction(
        company_id=cid, cash_account_id=n.caja.id, account_type="CASH",
        transaction_type="DEPOSIT", amount=10, balance_after=535,
        created_at=momento + timedelta(days=1),
    ))
    db.commit()
    estados, diferencias, _ = ejecutar(n, periodo, corte, "piloto-corte-historico")
    assert estados["C01"] == "warning"
    assert ("C01", f"operational-current:{n.caja.id}") not in diferencias
