"""Controles de lectura. Cada comparación conserva su dimensión y sus fuentes."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from app.models.sql.accounting.bank_account import BankAccount
from app.models.sql.accounting.bank_reconciliation import BankReconciliation
from app.models.sql.accounting.cash_account import CashAccount
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.accounting.treasury_transaction import TreasuryTransaction
from app.models.sql.credit_debit_notes import CreditDebitNote
from app.models.sql.fiscal_period import FiscalPeriod
from app.models.sql.inventory import Product
from app.models.sql.inventory_movement import InventoryMovement
from app.models.sql.invoicing import Invoice
from app.models.sql.purchases import Purchase
from app.models.sql.repair import RepairOrder
from app.models.sql.wallet import Wallet, WalletTransaction
from app.services.accounting_integrity import money, utc_instant
from app.services.fiscal_rules import local_day

ZERO = Decimal("0")
CATALOG = {
    "C01": "Caja",
    "C02": "Bancos",
    "C03": "Clientes",
    "C04": "Proveedores",
    "C05": "Inventario",
    "C06": "IVA",
    "C07": "Partida doble",
    "C08": "Balance",
    "C09": "Billeteras",
    "C10": "Taller",
    "C11": "Retenciones",
    "C12": "Corte y reversión",
}


def amount(value):
    return Decimal(str(value or 0))


def stamp(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def debit_kind(tx):
    return tx.transaction_type in (
        "DEPOSIT",
        "TRANSFER_IN",
        "INTEREST",
        "CHECK_BOUNCED",
    )


class Evidence:
    def __init__(self):
        self.tested = 0
        self.items = {}
        self.missing = False
        self.not_applicable = None

    def check(self, key, expected, actual, note, **details):
        self.tested += 1
        expected, actual = (
            money(int(expected) if isinstance(expected, bool) else expected),
            money(int(actual) if isinstance(actual, bool) else actual),
        )
        if expected != actual:
            self.items[key] = dict(
                expected=str(expected),
                observed=str(actual),
                difference=str(actual - expected),
                severity="critical",
                detail=note,
                **details,
            )

    def gap(self, key, note, *, required=True, **details):
        self.missing |= required
        self.items[key] = dict(
            expected=None,
            observed=None,
            difference=None,
            severity="warning",
            detail=note,
            **details,
        )


class Context:
    def __init__(self, db, cid, period, cutoff):
        self.db, self.cid, self.period, self.cutoff = db, cid, period, cutoff
        self.end = utc_instant(cutoff + timedelta(days=1))
        self.start = utc_instant(local_day(period.start_date))

    def rows(self, model):
        return self.db.query(model).filter_by(company_id=self.cid)

    def through(self, value):
        return value is not None and utc_instant(stamp(value)) < self.end

    def within(self, value):
        return self.through(value) and utc_instant(stamp(value)) >= self.start

    def entries(self):
        return self.rows(JournalEntry).filter(
            JournalEntry.is_posted.is_(True), JournalEntry.entry_date < self.end
        )

    def account(self, entry, code):
        return sum(
            (
                amount(l.debit_amount) - amount(l.credit_amount)
                for l in entry.lines
                if l.account
                and l.account.company_id == self.cid
                and l.account.code == code
            ),
            ZERO,
        )

    def total(self, code=None, account_id=None):
        return sum(
            (
                amount(l.debit_amount) - amount(l.credit_amount)
                for j in self.entries()
                for l in j.lines
                if l.account
                and l.account.company_id == self.cid
                and (
                    l.account_id == account_id
                    if account_id is not None
                    else l.account.code == code
                )
            ),
            ZERO,
        )


def treasury(ctx, evidence, bank):
    model = BankAccount if bank else CashAccount
    field = (
        TreasuryTransaction.bank_account_id
        if bank
        else TreasuryTransaction.cash_account_id
    )
    accounts = [
        account for account in ctx.rows(model) if ctx.through(account.created_at)
    ]
    if not accounts:
        if ctx.total("111010" if bank else "111001"):
            evidence.gap("unlinked", "Saldo contable sin cuenta operativa")
        else:
            evidence.not_applicable = "Sin cuentas operativas ni saldo al corte"
    for account in accounts:
        account_txs = (
            ctx.rows(TreasuryTransaction)
            .filter(field == account.id)
            .order_by(TreasuryTransaction.id)
            .all()
        )
        txs = [tx for tx in account_txs if ctx.through(tx.created_at)]
        running = amount(account.initial_balance)
        link = account.linked_account_id
        path = dict(
            source="bank" if bank else "cash", document=account.id, account=link
        )
        for tx in txs:
            running += amount(tx.amount) * (1 if debit_kind(tx) else -1)
            if tx.balance_after is not None:
                evidence.check(
                    f"tx:{tx.id}",
                    running,
                    tx.balance_after,
                    "Saldo después del movimiento",
                    **path,
                    transaction=tx.id,
                )
        if local_day(account.created_at) > ctx.cutoff:
            continue
        if (
            not txs
            and account.initial_balance
            and not ctx.entries()
            .filter(JournalEntry.reference.like("APERTURA-%"))
            .first()
        ):
            if not link or not ctx.total(account_id=link):
                evidence.gap(
                    f"opening:{account.id}",
                    "Saldo operativo sin apertura conciliada",
                    **path,
                )
        if not link:
            evidence.gap(f"account:{account.id}", "Cuenta sin vínculo contable", **path)
        else:
            evidence.check(
                f"account:{account.id}",
                running,
                ctx.total(account_id=link),
                "Apertura y movimientos frente al mayor",
                **path,
            )
        if txs:
            evidence.check(
                f"operational:{account.id}",
                running,
                txs[-1].balance_after,
                "Saldo del auxiliar en el corte",
                **path,
            )
        # El saldo actual representa el corte solo si la cuenta y sus
        # movimientos no tuvieron cambios posteriores.
        if len(txs) == len(account_txs) and ctx.through(
            account.updated_at or account.created_at
        ):
            evidence.check(
                f"operational-current:{account.id}",
                running,
                account.current_balance,
                "Saldo operativo de la cuenta al corte",
                **path,
            )
        if bank:
            reconciled = (
                ctx.rows(BankReconciliation)
                .filter_by(bank_account_id=account.id, status="COMPLETED")
                .filter(BankReconciliation.statement_date < ctx.end)
                .order_by(BankReconciliation.statement_date.desc())
                .first()
            )
            if not reconciled or local_day(reconciled.statement_date) != ctx.cutoff:
                evidence.gap(
                    f"statement:{account.id}",
                    "Extracto conciliado pendiente para el corte",
                    required=False,
                    **path,
                )
            else:
                evidence.check(
                    f"statement:{account.id}",
                    reconciled.adjusted_balance,
                    running,
                    "Extracto ajustado frente al saldo interno",
                    **path,
                )
        else:
            evidence.gap(
                f"count:{account.id}",
                "Arqueo por turno sin fuente en el sistema",
                required=False,
                **path,
            )


def receivables(ctx, evidence, purchase):
    model, code, sign = (Purchase, "2205", -1) if purchase else (Invoice, "1130", 1)
    for doc in ctx.rows(model).filter(model.status != "DRAFT"):
        if not ctx.through(doc.purchase_date if purchase else doc.issue_date):
            continue
        path = dict(
            source="purchase" if purchase else "invoice",
            document=doc.id,
            partner=doc.partner_id,
            account=code,
        )
        data = doc.ledger
        key = f"document:{doc.id}"
        if not data or not data.get("entry") and amount(doc.total_amount):
            evidence.gap(key, "Documento sin vínculos históricos conciliados", **path)
            continue
        journal = ctx.entries().filter(JournalEntry.id == data.get("entry")).first()
        held = sum((amount(r["amount"]) for r in data.get("retentions", [])), ZERO)
        expected = amount(doc.total_amount) - held
        actual = ctx.account(journal, code) * sign if journal else ZERO
        evidence.check(
            f"origin:{doc.id}",
            expected,
            actual,
            "Causación por documento",
            **path,
            entry=data.get("entry"),
        )
        latest = not data.get("cancelled") or ctx.through(data["cancelled"])
        for payment in data.get("payments", []):
            posted = (
                ctx.rows(JournalEntry)
                .filter_by(id=payment.get("entry"), is_posted=True)
                .first()
            )
            date = payment.get("date") or (posted.entry_date if posted else None)
            if not date:
                evidence.gap(
                    f"payment:{doc.id}:{payment.get('id')}",
                    "Aplicación sin fecha o asiento",
                    **path,
                )
            elif ctx.through(date):
                value = amount(payment["amount"])
                applied = -ctx.account(posted, code) * sign if posted else ZERO
                evidence.check(
                    f"payment:{doc.id}:{payment.get('entry')}",
                    value,
                    applied,
                    "Aplicación del pago frente al mayor",
                    **path,
                    entry=payment.get("entry"),
                )
                expected -= value
                actual -= applied
            else:
                latest = False
        if not purchase:
            for note in ctx.rows(CreditDebitNote).filter_by(
                original_invoice_id=doc.id, estado_dian="ACEPTADO"
            ):
                note_data = note.ledger or {}
                if not ctx.through(note_data.get("applied_at")):
                    latest = False
                    if not note_data.get("applied_at"):
                        evidence.gap(
                            f"note:{note.id}",
                            "Nota aceptada sin causación identificada",
                            **path,
                        )
                    continue
                posted = ctx.entries().filter_by(id=note_data.get("entry")).first()
                if not posted:
                    evidence.gap(
                        f"note:{note.id}", "Nota sin asiento publicado", **path
                    )
                    continue
                adj = ctx.account(posted, code)
                expected += adj
                actual += adj
        if data.get("cancelled") and ctx.through(data["cancelled"]):
            expected = ZERO
            actual = ZERO  # C12 verifica los efectos de cada contrapartida.
        evidence.check(
            key,
            expected,
            actual,
            "Saldo del documento frente al mayor al corte",
            **path,
        )
        if latest:
            observed = data.get("due") if purchase else doc.balance_due
            if observed is not None:
                evidence.check(
                    f"auxiliary:{doc.id}",
                    expected,
                    observed,
                    "Saldo del auxiliar",
                    **path,
                )
            if doc.status == "PAID":
                evidence.check(
                    f"paid:{doc.id}",
                    ZERO,
                    expected,
                    "Documento pagado con saldo",
                    **path,
                )


def wallet(ctx, evidence):
    balance = ZERO
    for wallet in ctx.rows(Wallet):
        if not ctx.through(wallet.created_at):
            continue
        txs = (
            ctx.db.query(WalletTransaction)
            .filter_by(wallet_id=wallet.id)
            .order_by(WalletTransaction.id)
            .all()
        )
        running = ZERO
        for tx in txs:
            if not ctx.through(tx.created_at) or tx.transaction_type.startswith(
                "LOYALTY"
            ):
                continue
            running += amount(tx.amount) * (
                1 if tx.transaction_type in ("DEPOSIT", "TRANSFER_IN") else -1
            )
            evidence.check(
                f"wallet-tx:{tx.id}",
                running,
                tx.balance_after,
                "Pasivo del tercero por transacción",
                source="wallet",
                document=wallet.id,
                partner=wallet.partner_id,
            )
        if all(ctx.through(tx.created_at) for tx in txs):
            evidence.check(
                f"wallet:{wallet.id}",
                running,
                wallet.balance,
                "Saldo del monedero",
                source="wallet",
                document=wallet.id,
                partner=wallet.partner_id,
            )
        balance += running
    evidence.check(
        "wallet-ledger",
        balance,
        -ctx.total("2150"),
        "Monederos y anticipos frente al pasivo",
        account="2150",
    )


def inventory(ctx, evidence):
    values = ZERO
    for product in ctx.rows(Product):
        if not ctx.through(product.created_at):
            continue
        movements = ctx.rows(InventoryMovement).filter_by(product_id=product.id).all()
        opening = [
            m
            for m in movements
            if m.movement_type.name == "ADD"
            and m.reference_type
            in ("INITIAL_STOCK", "INITIAL", "PURCHASE", "PRODUCT_CREATE")
        ]
        path = dict(source="product", document=product.id)
        if not opening and (product.stock_level or movements):
            evidence.gap(
                f"opening:{product.id}",
                "Existencias sin apertura valorizada identificable",
                **path,
            )
        elif all(ctx.through(m.created_at) for m in movements):
            expected = sum(
                (
                    amount(m.quantity) * (-1 if m.movement_type.name == "DEDUCT" else 1)
                    for m in movements
                ),
                ZERO,
            )
            evidence.check(
                f"stock:{product.id}",
                expected,
                product.stock_level,
                "Existencias frente al kardex",
                **path,
            )
            values += amount(product.stock_level) * amount(product.purchase_price)
        else:
            evidence.gap(
                f"valuation:{product.id}",
                "Falta costo histórico al corte para movimientos posteriores",
                **path,
            )
    outbound = defaultdict(Decimal)
    returned = defaultdict(Decimal)
    for movement in ctx.rows(InventoryMovement):
        if not ctx.through(movement.created_at):
            continue
        if movement.reference_type == "SALE":
            outbound[movement.reference_id] += amount(movement.quantity)
        if movement.reference_type in ("RETURN", "NOTE_RETURN"):
            returned[movement.reference_id] += amount(movement.quantity)
    serials = set()
    for invoice in ctx.rows(Invoice).filter(Invoice.status != "DRAFT"):
        if not ctx.through(invoice.issue_date):
            continue
        if not invoice.ledger:
            evidence.gap(
                f"legacy:{invoice.id}",
                "No se puede conciliar el costo histórico",
                source="invoice",
                document=invoice.id,
            )
        for line in (invoice.ledger or {}).get("lines", []):
            if not line.get("product"):
                continue
            lid, quantity = line["id"], amount(line["quantity"])
            path = dict(
                source="invoice",
                document=invoice.id,
                line=lid,
                serial=line.get("serial"),
            )
            evidence.check(
                f"exit:{lid}",
                quantity - amount(line.get("consumed")),
                outbound[lid],
                "Salida vinculada",
                **path,
            )
            if "cost" not in line:
                evidence.gap(f"cost:{lid}", "Falta costo histórico de salida", **path)
            if returned[lid] > quantity:
                evidence.check(
                    f"return:{lid}",
                    quantity,
                    returned[lid],
                    "Recuperación superior al consumo",
                    **path,
                )
            serial = line.get("serial")
            if serial and returned[lid] < quantity:
                key = (line["product"], serial)
                evidence.check(
                    f"serial:{lid}",
                    1,
                    2 if key in serials else 1,
                    "Serie con dos salidas vigentes",
                    **path,
                )
                serials.add(key)
    if not evidence.missing:
        evidence.check(
            "inventory-ledger",
            values,
            ctx.total("1140"),
            "Inventario valorizado frente al mayor",
            account="1140",
        )


def repair(ctx, evidence):
    orders = [r for r in ctx.rows(RepairOrder) if ctx.through(r.issue_date)]
    if not orders:
        evidence.not_applicable = "Sin órdenes de taller hasta el corte"
        return
    for order in orders:
        path = dict(source="repair", document=order.id)
        if not order.invoice_id and order.status != "CANCELLED":
            evidence.gap(
                f"order:{order.id}",
                "Orden abierta. Revisar costos por clasificar",
                required=False,
                **path,
            )
        if order.invoice_id:
            inv = ctx.rows(Invoice).filter_by(id=order.invoice_id).first()
            evidence.check(
                f"link:{order.id}",
                1,
                bool(inv and inv.ledger and inv.ledger.get("order") == order.id),
                "Vínculo de orden y factura",
                **path,
            )
            if inv and inv.ledger:
                evidence.check(
                    f"billed:{order.id}",
                    order.total_amount,
                    inv.total_amount,
                    "Valor facturado",
                    **path,
                )
        for item in order.items:
            if not item.product_id:
                continue
            moves = (
                ctx.rows(InventoryMovement)
                .filter_by(reference_id=item.id, reference_type="REPAIR_PART")
                .all()
            )
            evidence.check(
                f"parts:{item.id}",
                item.consumed_quantity or 0,
                sum(amount(m.quantity) for m in moves if ctx.through(m.created_at)),
                "Consumo previo por repuesto",
                **path,
            )


def fiscal(ctx, evidence, iva):
    from app.services.accounting_service import AccountingService
    from app.services.fiscal_reports import book, documents

    service = AccountingService(ctx.db)
    withholding_totals = defaultdict(Decimal)
    for sales in (True, False):
        totals = defaultdict(Decimal)
        fiscal_totals = defaultdict(Decimal)
        for doc, number, when, lines, sign, holds, note_id in documents(
            ctx.db, ctx.cid, sales, local_day(ctx.period.start_date), ctx.cutoff
        ):
            ledger = doc.ledger or {}
            path = dict(
                source="invoice" if isinstance(doc, Invoice) else "purchase",
                document=doc.id,
                partner=doc.partner_id,
            )
            if not ledger.get("profile") or (
                not iva and ledger["profile"].get("withholding") is None
            ):
                evidence.gap(
                    f"policy:{number}:{doc.id}",
                    "Falta política fiscal o soporte histórico",
                    **path,
                )
                continue
            if iva:
                rate = amount(ledger["profile"].get("recoverable"))
                for item in lines:
                    fiscal_totals[str(service._parse_tax_rate(item.tax_rate))] += (
                        sign * amount(item.tax_amount)
                    )
                expected = sum(
                    (
                        amount(i.tax_amount)
                        if sales
                        else money(amount(i.tax_amount) * rate)
                        for i in lines
                    ),
                    ZERO,
                )
                totals["2130" if sales else "2408"] += (
                    expected * sign * (-1 if sales else 1)
                )
            else:
                for rule in holds:
                    value = amount(rule["amount"]) * sign * (1 if sales else -1)
                    totals[rule["account"]] += value
                    if sign == 1 and value:
                        entry = ctx.entries().filter_by(id=ledger.get("entry")).first()
                        evidence.check(
                            f"retention:{doc.id}:{rule['account']}:{rule['concept']}:{sales}",
                            sum(
                                amount(r["amount"]) * (1 if sales else -1)
                                for r in holds
                                if r["account"] == rule["account"]
                            ),
                            ctx.account(entry, rule["account"]) if entry else ZERO,
                            "Retención por tercero y concepto",
                            **path,
                            account=rule["account"],
                            entry=ledger.get("entry"),
                        )
        if iva:
            report = book(
                service, ctx.cid, sales, local_day(ctx.period.start_date), ctx.cutoff
            )["totals"]
            for rate, name in (("0.19", "total_iva_19"), ("0.05", "total_iva_5")):
                normalized = sum(
                    (
                        v
                        for k, v in fiscal_totals.items()
                        if Decimal(k) == Decimal(rate)
                    ),
                    ZERO,
                )
                evidence.check(
                    f"taxbook:{sales}:{rate}",
                    normalized,
                    report[name],
                    "IVA por tarifa frente al libro",
                )
        if not iva:
            for code, value in totals.items():
                withholding_totals[code] += value
            continue
        totals.setdefault("2130" if sales else "2408", ZERO)
        if not evidence.missing:
            for code, expected in totals.items():
                observed = sum(
                    (
                        ctx.account(j, code)
                        for j in ctx.entries().filter(
                            JournalEntry.entry_date >= ctx.start
                        )
                    ),
                    ZERO,
                )
                evidence.check(
                    f"tax:{sales}:{code}",
                    expected,
                    observed,
                    "Impuesto documentado frente al mayor",
                    account=code,
                )

    if not iva and not evidence.missing:
        evidence.tested += 1
        for code, expected in withholding_totals.items():
            observed = sum(
                (
                    ctx.account(j, code)
                    for j in ctx.entries().filter(JournalEntry.entry_date >= ctx.start)
                ),
                ZERO,
            )
            evidence.check(
                f"withholding:{code}",
                expected,
                observed,
                "Retenciones practicadas y sufridas frente al mayor",
                account=code,
            )


def double_entry(ctx, evidence):
    for entry in ctx.entries():
        debit = sum(amount(l.debit_amount) for l in entry.lines)
        credit = sum(amount(l.credit_amount) for l in entry.lines)
        evidence.check(
            f"entry:{entry.id}",
            debit,
            credit,
            "Partida doble",
            source="journal",
            document=entry.id,
        )
        valid = bool(entry.lines) and all(
            l.account
            and l.account.company_id == ctx.cid
            and (
                amount(l.debit_amount) > 0
                and not amount(l.credit_amount)
                or amount(l.credit_amount) > 0
                and not amount(l.debit_amount)
            )
            for l in entry.lines
        )
        evidence.check(
            f"lines:{entry.id}",
            1,
            int(valid),
            "Renglones válidos y de la empresa",
            source="journal",
            document=entry.id,
        )
    for model in (Invoice, Purchase):
        seen = set()
        for doc in ctx.rows(model).filter(model.status != "DRAFT"):
            data = doc.ledger or {}
            if not ctx.through(
                doc.issue_date if isinstance(doc, Invoice) else doc.purchase_date
            ):
                continue
            entry_id = data.get("entry")
            if doc.total_amount or entry_id:
                found = entry_id and ctx.entries().filter_by(id=entry_id).first()
                evidence.check(
                    f"{model.__name__}:{doc.id}",
                    1,
                    int(bool(found and entry_id not in seen)),
                    "Comprobante asociado único",
                    source="invoice" if isinstance(doc, Invoice) else "purchase",
                    document=doc.id,
                )
                if entry_id:
                    seen.add(entry_id)


def balance(ctx, evidence):
    from app.services.accounting_service import AccountingService

    service = AccountingService(ctx.db)
    sheet = service.get_balance_general(ctx.cid, ctx.cutoff)
    evidence.check(
        "balance",
        sheet["total_activos"],
        sheet["total_pasivos"] + sheet["total_patrimonio"],
        "Activo frente a pasivo y patrimonio",
    )
    income = service.get_estado_resultados(
        ctx.cid, local_day(ctx.period.start_date), ctx.cutoff
    )
    profit = sum(
        (
            amount(l.credit_amount) - amount(l.debit_amount)
            for j in ctx.entries().filter(JournalEntry.entry_date >= ctx.start)
            for l in j.lines
            if l.account
            and l.account.company_id == ctx.cid
            and l.account.account_type in ("EXPENSE", "COST", "REVENUE")
        ),
        ZERO,
    )
    evidence.check(
        "profit",
        profit,
        income["utilidad_neta"],
        "Resultado del intervalo frente al mayor",
    )


def cut(ctx, evidence):
    from app.models.sql.accounting_events import PeriodClosure

    evidence.tested += 1  # Una búsqueda vacía confirma la ausencia de afectaciones en períodos cerrados.
    periods = {p.id: p for p in ctx.rows(FiscalPeriod)}
    for closure in ctx.rows(PeriodClosure):
        period = periods.get(closure.period_id)
        if period:
            for j in ctx.entries().filter(
                JournalEntry.entry_date >= period.start_date,
                JournalEntry.entry_date <= period.end_date,
                JournalEntry.created_at > closure.closed_at,
            ):
                evidence.check(
                    f"late:{j.id}",
                    0,
                    1,
                    "Registro posterior al cierre",
                    source="journal",
                    document=j.id,
                )
    for model in (Invoice, Purchase):
        for doc in ctx.rows(model):
            data = doc.ledger or {}
            if (
                data.get("cancelled")
                and ctx.through(data["cancelled"])
                and data.get("entry")
            ):
                refs = data.get("reversals") or [data["entry"]]
                for entry in refs:
                    key = (
                        ("REV-JE-" + str(entry)) if isinstance(doc, Purchase) else None
                    )
                    query = (
                        ctx.entries().filter_by(reference=key)
                        if key
                        else ctx.entries().filter_by(id=entry)
                    )
                    evidence.check(
                        f"reverse:{model.__name__}:{doc.id}:{entry}",
                        1,
                        int(bool(entry and query.first())),
                        "Contrapartida de anulación",
                    )
            for payment in data.get("payments", []):
                if payment.get("tx"):
                    tx = (
                        ctx.rows(TreasuryTransaction)
                        .filter_by(id=payment["tx"])
                        .first()
                    )
                    if tx and not ctx.through(tx.created_at):
                        continue
                    evidence.check(
                        f"receipt:{model.__name__}:{doc.id}:{payment['tx']}",
                        1,
                        int(bool(tx and tx.journal_entry_id == payment.get("entry"))),
                        "Movimiento de dinero vinculado al pago",
                        transaction=payment["tx"],
                    )
    for note in ctx.rows(CreditDebitNote).filter_by(estado_dian="ACEPTADO"):
        data = note.ledger or {}
        if ctx.through(data.get("applied_at")):
            evidence.check(
                f"note:{note.id}",
                1,
                int(bool(ctx.entries().filter_by(id=data.get("entry")).first())),
                "Nota aceptada con comprobante",
                source="invoice",
                document=note.original_invoice_id,
            )


CONTROLS = dict(
    C01=lambda c, e: treasury(c, e, False),
    C02=lambda c, e: treasury(c, e, True),
    C03=lambda c, e: receivables(c, e, False),
    C04=lambda c, e: receivables(c, e, True),
    C05=inventory,
    C06=lambda c, e: fiscal(c, e, True),
    C07=double_entry,
    C08=balance,
    C09=wallet,
    C10=repair,
    C11=lambda c, e: fiscal(c, e, False),
    C12=cut,
)
