"""Controles comunes a los asientos manuales, automáticos y sus auxiliares."""

from datetime import UTC, date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from app.core.tenant_context import current_tenant_id
from app.models.sql.accounting.chart_of_accounts import ChartOfAccounts
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.accounting.journal_entry_line import JournalEntryLine
from app.models.sql.accounting.treasury_transaction import TreasuryTransaction
from app.models.sql.accounting_events import (
    AccountingEvent,
    AccountingRevision,
    FiscalPolicy,
)
from app.models.sql.accounting.bank_account import BankAccount
from app.models.sql.accounting.cash_account import CashAccount
from app.models.sql.inventory import Product
from app.models.sql.inventory_movement import InventoryMovement
from app.models.sql.repair import RepairOrder
from app.models.sql.accounting.bank_reconciliation import BankReconciliation
from app.models.sql.company import Company
from app.models.sql.credit_debit_notes import CreditDebitNote
from app.models.sql.fiscal_period import FiscalPeriod
from app.models.sql.invoicing import Invoice
from app.models.sql.purchases import Purchase, PurchasePayment
from app.models.sql.wallet import Wallet, WalletTransaction

BOGOTA = ZoneInfo("America/Bogota")


def money(value):
    try:
        value = Decimal(str(value))
        if not value.is_finite():
            raise ValueError("Importe inválido")
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("Importe inválido") from exc


def validate_totals(lines, total, currency="COP"):
    if currency != "COP":
        raise ValueError("Moneda sin conversión autorizada")
    if not lines or any(money(v) < 0 for v in lines):
        raise ValueError("Se requieren líneas con importes no negativos")
    expected = sum((money(v) for v in lines), Decimal(0))
    if expected != Decimal(str(total)):
        raise ValueError("El total no coincide con las líneas")
    return expected


def line_amounts(line):
    debit, credit = (
        Decimal(str(v if v is not None else 0))
        for v in (line.debit_amount, line.credit_amount)
    )
    if any(
        not v.is_finite() or v < 0 or v != money(v) for v in (debit, credit)
    ) or bool(debit) == bool(credit):
        raise ValueError(
            "Cada línea requiere un único lado positivo con máximo dos decimales"
        )
    return debit, credit


def validate_lines(db, company_id, lines):
    accounts = {r.account_id for r in lines}
    valid = (
        db.query(ChartOfAccounts.id)
        .filter(
            ChartOfAccounts.company_id == company_id,
            ChartOfAccounts.is_active.is_(True),
            ChartOfAccounts.id.in_(accounts),
        )
        .all()
    )
    if len(valid) != len(accounts):
        raise ValueError("Cuenta inactiva, inexistente o de otra empresa")
    balance = Decimal(0)
    for line in lines:
        debit, credit = line_amounts(line)
        balance += debit - credit
    if balance or not lines:
        raise ValueError(
            "Journal entry must be balanced: el asiento debe estar cuadrado"
        )


def utc_instant(value):
    if not isinstance(value, datetime):
        value = datetime.combine(value, time.min, BOGOTA)
    # SQLite devuelve marcas sin zona para instantes almacenados en UTC.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def lock_company(db, cid):
    if current_tenant_id.get() not in (None, cid):
        raise ValueError("Empresa no autorizada")
    if not db.query(Company.id).filter_by(id=cid).with_for_update().first():
        raise ValueError("Empresa inexistente")


def require_period(db, cid, when):
    instant = utc_instant(when)
    with db.no_autoflush:
        lock_company(db, cid)
        periods = (
            db.query(FiscalPeriod)
            .filter(
                FiscalPeriod.company_id == cid,
                FiscalPeriod.start_date <= instant,
                FiscalPeriod.end_date >= instant,
            )
            .order_by(FiscalPeriod.id)
            .populate_existing()
            .with_for_update()
            .all()
        )
        if len(periods) != 1 or periods[0].is_closed is not False:
            raise ValueError(
                "Se requiere un único período fiscal abierto para la fecha contable"
            )
        return periods[0]


def _scope(db, row, now):
    if isinstance(row, JournalEntryLine):
        parent = (
            row.journal_entry
            if row.journal_entry_id is None
            else db.get(JournalEntry, row.journal_entry_id)
        )
        if not parent:
            raise ValueError("Falta el asiento de la línea")
        row = parent
    if isinstance(row, JournalEntry):
        db.info.setdefault("entries_to_check", set()).add(row)
        return row.company_id, row.entry_date or now
    if isinstance(row, AccountingEvent):
        return row.company_id, row.effective_date
    if isinstance(row, (CreditDebitNote, TreasuryTransaction)):
        return row.company_id, row.created_at or now
    if isinstance(row, PurchasePayment):
        return db.get(Purchase, row.purchase_id).company_id, row.payment_date or now
    if isinstance(row, WalletTransaction):
        return db.get(Wallet, row.wallet_id).company_id, row.created_at or now
    if isinstance(row, (Invoice, Purchase)) and row.status not in (None, "DRAFT"):
        # Un cobro posterior tiene fecha propia. No reabrir la venta original.
        if (
            row in db.dirty
            and not any(
                attr.history.has_changes()
                for attr in inspect(row).attrs
                if attr.key
                in (
                    "issue_date",
                    "purchase_date",
                    "total_amount",
                    "currency",
                    "partner_id",
                )
            )
            and "DRAFT" not in inspect(row).attrs.status.history.deleted
        ):
            return row.company_id, now
        when = row.issue_date if isinstance(row, Invoice) else row.purchase_date
        return row.company_id, when or now
    return None


@event.listens_for(Session, "before_flush")
def check_periods(db, context, instances):
    now = datetime.now(UTC)
    scopes = set()
    changed = set()
    rows = list(db.new) + list(db.dirty) + list(db.deleted)
    policies = []
    for row in rows:
        if row in db.dirty and not db.is_modified(row, include_collections=False):
            continue
        if hasattr(row, "company_id") and inspect(row).attrs.company_id.history.deleted:
            raise ValueError("No se puede cambiar la empresa de un registro")
        if isinstance(row,FiscalPeriod) and row not in db.new and inspect(row).attrs.is_closed.history.has_changes():
            if db.info.get("audit_closing_period")!=(row.company_id,row.id) or not row.is_closed:
                raise ValueError("Use el cierre del Centro de control")
        if isinstance(row,(CashAccount,BankAccount,Product,InventoryMovement,Wallet,RepairOrder,BankReconciliation,ChartOfAccounts)) and row.company_id is not None:
            changed.add(row.company_id)
        if isinstance(row, (FiscalPolicy, FiscalPeriod)):
            changed.add(row.company_id)
            if isinstance(row, FiscalPeriod) and utc_instant(
                row.start_date
            ) > utc_instant(row.end_date):
                raise ValueError("Período invertido")
        if isinstance(row, FiscalPolicy) and row not in db.deleted:
            policies.append(row)
        if isinstance(row, JournalEntryLine) and row not in db.deleted:
            # Validar antes de que NUMERIC redondee silenciosamente una fracción.
            line_amounts(row)
        if isinstance(
            row, (Purchase, Invoice, TreasuryTransaction, AccountingEvent)
        ) and row.currency not in (None, "COP"):
            raise ValueError("Moneda sin conversión autorizada")
        if isinstance(
            row, (TreasuryTransaction, WalletTransaction, PurchasePayment)
        ) and money(row.amount) != Decimal(str(row.amount)):
            raise ValueError("El movimiento requiere máximo dos decimales")
        scope = _scope(db, row, now)
        if scope:
            cid, when = scope
            scopes.add((cid, utc_instant(when)))
            changed.add(cid)
        if isinstance(row, JournalEntry) and row in db.dirty:
            for old in inspect(row).attrs.entry_date.history.deleted:
                scopes.add((row.company_id, utc_instant(old)))
    if scopes and any(isinstance(row, FiscalPeriod) for row in rows):
        raise ValueError("Guarde primero la configuración del período")
    for cid, when in sorted(scopes):
        require_period(db, cid, when)
    for cid in sorted(changed):
        lock_company(db, cid)
        for row in policies:
            if row.company_id != cid:
                continue
            if any(
                other is not row
                and other.company_id == cid
                and other.concept == row.concept
                and other.starts <= (row.ends or date.max)
                and row.starts <= (other.ends or date.max)
                for other in policies
            ):
                raise ValueError("Vigencias fiscales superpuestas")
            clash = (
                db.query(FiscalPolicy.id)
                .filter(
                    FiscalPolicy.company_id == row.company_id,
                    FiscalPolicy.concept == row.concept,
                    FiscalPolicy.id != row.id,
                    FiscalPolicy.starts <= (row.ends or date.max),
                    (FiscalPolicy.ends.is_(None)) | (FiscalPolicy.ends >= row.starts),
                )
                .first()
            )
            if clash:
                raise ValueError("Vigencias fiscales superpuestas")
        rev = (
            db.query(AccountingRevision)
            .filter_by(company_id=cid)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )
        if rev is None:
            db.add(AccountingRevision(company_id=cid, version=1))
        else:
            rev.version += 1


@event.listens_for(Session, "before_commit")
def check_posted(db):
    if db.info.get("accounting_operation"):
        raise ValueError("Confirmación interna no permitida")
    db.flush()
    for entry in db.info.get("entries_to_check", ()):
        if inspect(entry).persistent and entry.is_posted:
            validate_lines(
                db,
                entry.company_id,
                db.query(JournalEntryLine).filter_by(journal_entry_id=entry.id).all(),
            )


@event.listens_for(Session, "after_transaction_end")
def clear_checks(db, transaction):
    if transaction.parent is None:
        db.info.pop("entries_to_check", None)
