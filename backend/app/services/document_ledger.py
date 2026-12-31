"""Comprobantes por origen. Los valores positivos son débitos, los negativos créditos."""

from datetime import datetime, timezone
from decimal import Decimal as D
from app.models.sql.accounting.bank_account import BankAccount
from app.models.sql.accounting.cash_account import CashAccount
from app.models.sql.accounting.chart_of_accounts import ChartOfAccounts
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.accounting.journal_entry_line import JournalEntryLine
from app.models.sql.accounting.treasury_transaction import TreasuryTransaction
from app.models.sql.inventory import Product
from app.models.sql.inventory_movement import InventoryMovement, InventoryMovementType
from app.models.sql.partners import Partner
from app.models.sql.wallet import Wallet, WalletTransaction
from app.services.accounting_integrity import money, require_period, validate_lines
from app.services.fiscal_rules import ZERO


def now():
    return datetime.now(timezone.utc)


def account(db, cid, key):
    query = db.query(ChartOfAccounts).filter_by(company_id=cid, is_active=True)
    row = (
        query.filter_by(id=key).first()
        if isinstance(key, int)
        else query.filter_by(code=key).first()
    )
    if not row:
        raise ValueError(f"Cuenta contable no disponible: {key}")
    return row


def partner(db, cid, pid):
    if (
        not db.query(Partner.id)
        .filter_by(id=pid, company_id=cid, is_active=True)
        .first()
    ):
        raise ValueError("Tercero inexistente o inactivo")


def post(db, cid, ref, rows, when=None):
    when = when or now()
    require_period(db, cid, when)
    lines = []
    for key, amount in rows:
        if amount:
            lines.append(
                JournalEntryLine(
                    account_id=account(db, cid, key).id,
                    debit_amount=max(amount, ZERO),
                    credit_amount=max(-amount, ZERO),
                    description=ref,
                )
            )
    if not lines:
        return None
    validate_lines(db, cid, lines)
    je = JournalEntry(
        company_id=cid, reference=ref, description=ref, entry_date=when, is_posted=True
    )
    db.add(je)
    db.flush()
    for line in lines:
        line.journal_entry_id = je.id
        db.add(line)
    db.flush()
    return je.id


def reverse(db, cid, entry_id):
    if not entry_id:
        return
    original = (
        db.query(JournalEntry)
        .filter_by(company_id=cid, id=entry_id, is_posted=True)
        .one()
    )
    return post(
        db,
        cid,
        f"REV-JE-{entry_id}",
        [(l.account_id, l.credit_amount - l.debit_amount) for l in original.lines],
    )


def product(db, cid, pid):
    obj = db.query(Product).filter_by(company_id=cid, id=pid).with_for_update().first()
    if not obj:
        raise ValueError("Producto no disponible para la empresa")
    return obj


def move(db, cid, pid, quantity, ref, source_id, unit=None, revalue=False):
    obj = product(db, cid, pid)
    old = obj.stock_level
    new = old + quantity
    if new < 0:
        raise ValueError("Inventario insuficiente")
    cost = obj.purchase_price if unit is None else unit
    if cost is None or cost < 0:
        raise ValueError("Costo inválido")
    if revalue and new:
        value = old * obj.purchase_price + quantity * cost
        if value < 0:
            raise ValueError("La reversión dejaría inventario de valor negativo")
        obj.purchase_price = money(value / new)
    obj.stock_level = new
    db.add(
        InventoryMovement(
            product_id=pid,
            company_id=cid,
            quantity=abs(quantity),
            movement_type=InventoryMovementType.ADD
            if quantity > 0
            else InventoryMovementType.DEDUCT,
            reference_type=ref,
            reference_id=source_id,
            reference=f"{ref}-{source_id}",
        )
    )
    db.flush()
    return cost


def treasury_account(db, cid, method, aid):
    if method not in (
        "CASH",
        "BANK",
        "BANK_TRANSFER",
        "TRANSFER",
        "CHECK",
        "CARD",
        "DEBIT_CARD",
        "CREDIT_CARD",
    ):
        raise ValueError("Medio de pago desconocido")
    model = CashAccount if method == "CASH" else BankAccount
    query = db.query(model).filter_by(company_id=cid, is_active=True, currency="COP")
    matches = (
        (query.filter_by(id=aid) if aid is not None else query)
        .with_for_update()
        .limit(2)
        .all()
    )
    if len(matches) != 1 or not matches[0].linked_account_id:
        raise ValueError("Seleccione una cuenta activa con vínculo contable")
    result = matches[0]
    if account(db, cid, result.linked_account_id).account_type != "ASSET":
        raise ValueError("La cuenta de tesorería debe ser de activo")
    return result


def cash_move(db, cid, obj, amount, ref, je):
    if not amount or obj.current_balance + amount < 0:
        raise ValueError("Saldo insuficiente")
    obj.current_balance += amount
    cash = isinstance(obj, CashAccount)
    tx = TreasuryTransaction(
        company_id=cid,
        account_type="CASH" if cash else "BANK",
        cash_account_id=obj.id if cash else None,
        bank_account_id=None if cash else obj.id,
        amount=abs(amount),
        transaction_type="DEPOSIT" if amount > 0 else "WITHDRAWAL",
        reference=ref,
        description=ref,
        journal_entry_id=je,
        balance_after=obj.current_balance,
    )
    db.add(tx)
    db.flush()
    return tx.id


def wallet_move(db, invoice, amount, ref, wid=None):
    query = db.query(Wallet).filter_by(
        company_id=invoice.company_id,
        partner_id=invoice.partner_id,
        is_active=True,
        currency="COP",
    )
    rows = (query.filter_by(id=wid) if wid else query).with_for_update().limit(2).all()
    if not rows and amount > 0 and wid is None:
        wallet = Wallet(
            company_id=invoice.company_id, partner_id=invoice.partner_id, balance=ZERO
        )
        db.add(wallet)
        db.flush()
        rows = [wallet]
    if len(rows) != 1 or rows[0].balance + amount < 0:
        raise ValueError("Monedero no disponible o saldo insuficiente")
    w = rows[0]
    w.balance += amount
    db.add(
        WalletTransaction(
            wallet_id=w.id,
            transaction_type="DEPOSIT" if amount > 0 else "WITHDRAWAL",
            amount=abs(amount),
            balance_after=w.balance,
            description=ref,
            reference_type="INVOICE",
            reference_id=invoice.id,
        )
    )
    db.flush()
    return w.id


def collect(db, f, method, aid=None, received=None, wallet=0, advance=False):
    if (
        f.status not in ("ISSUED", "PARTIAL")
        or f.balance_due is None
        or f.balance_due <= 0
    ):
        raise ValueError("La factura no tiene saldo cobrable conciliado")
    cid = f.company_id
    method = method or "CASH"
    due = f.balance_due
    if method == "WALLET":
        wallet = received or wallet or due
        received = 0
    wallet = D(str(wallet or 0))
    cash = due - wallet if received is None else D(str(received))
    if (
        wallet < 0
        or wallet > due
        or cash < 0
        or cash + wallet <= 0
        or any(money(x) != x for x in (wallet, cash))
    ):
        raise ValueError("Importes de cobro inválidos")
    applied = min(due, cash + wallet)
    extra = cash + wallet - applied
    if extra and not advance and method != "CASH":
        raise ValueError("Pago superior al saldo")
    change = ZERO if advance else extra
    net = cash - change
    if advance and extra and wallet:
        raise ValueError("No mezcle un anticipo nuevo con saldo anterior")
    obj = treasury_account(db, cid, method, aid) if net else None
    records = f.ledger["payments"]
    ref = f"PAY-{f.id}-{len(records) + 1}"
    lines = [("1130", -applied), ("2150", wallet - (extra if advance else ZERO))]
    if net:
        lines.append((obj.linked_account_id, net))
    je = post(db, cid, ref, lines)
    tx = cash_move(db, cid, obj, net, ref, je) if net else None
    delta = (extra if advance else ZERO) - wallet
    wid = wallet_move(db, f, delta, ref) if delta else None
    record = dict(
        entry=je,
        tx=tx,
        method=method,
        account=obj.id if obj else None,
        net=str(net),
        amount=str(applied),
        wallet=str(delta),
        wallet_id=wid,
        date=now().isoformat(),
    )
    f.ledger = {**f.ledger, "payments": [*records, record]}
    f.balance_due -= applied
    f.amount_received = cash
    f.change_due = change
    f.status = "PARTIAL" if f.balance_due else "PAID"
    db.flush()
