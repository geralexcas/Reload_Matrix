"""Inventario de solo lectura. Las coincidencias de texto no prueban identidad."""

from collections import defaultdict

from app.models.sql.accounting.bank_account import BankAccount
from app.models.sql.accounting.cash_account import CashAccount
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.accounting.treasury_transaction import TreasuryTransaction
from app.models.sql.accounting_events import FiscalPolicy
from app.models.sql.company import Company
from app.models.sql.credit_debit_notes import CreditDebitNote
from app.models.sql.fiscal_period import FiscalPeriod
from app.models.sql.purchases import Purchase, PurchasePayment


def diagnostico(db, company_id):
    with db.no_autoflush:
        company = db.query(Company).filter_by(id=company_id).one()

        def rows(model):
            return db.query(model).filter_by(company_id=company_id).order_by(model.id)

        referencias = defaultdict(list)
        aperturas = []
        for asiento in rows(JournalEntry):
            ref = asiento.reference or ""
            if ref.startswith(("INV-", "WRN-")):
                referencias[ref].append(asiento.id)
            elif ref.startswith(("APERTURA-", "SI-", "BA-OPEN-", "CA-OPEN-")):
                aperturas.append(asiento.id)
        pagos = (
            db.query(PurchasePayment)
            .join(Purchase, Purchase.id == PurchasePayment.purchase_id)
            .filter(Purchase.company_id == company_id)
            .order_by(PurchasePayment.id)
        )
        return {
            "empresa": company_id,
            "politicas": [
                {
                    "concepto": p.concept,
                    "inicio": p.starts,
                    "fin": p.ends,
                    "fuente": p.source,
                    "parametros": p.parameters,
                }
                for p in rows(FiscalPolicy)
            ],
            "regimen": company.regimen,
            "periodos": [
                (p.id, p.start_date, p.end_date, p.is_closed)
                for p in rows(FiscalPeriod)
            ],
            "notas": [
                (n.id, n.original_invoice_id, n.estado_dian, n.amount)
                for n in rows(CreditDebitNote)
            ],
            "pagos": [(p.id, p.purchase_id, p.amount, p.reference) for p in pagos],
            "tesoreria": [
                (t.id, t.reference, t.amount, t.journal_entry_id)
                for t in rows(TreasuryTransaction)
            ],
            "sin_asiento_directo": [
                t.id for t in rows(TreasuryTransaction).filter_by(journal_entry_id=None)
            ],
            "cuentas_sin_vinculo": {
                m.__tablename__: [
                    c.id for c in rows(m).filter_by(linked_account_id=None)
                ]
                for m in (CashAccount, BankAccount)
            },
            "aperturas": aperturas,
            "referencias": dict(referencias),
            "ambiguas": {k: v for k, v in referencias.items() if len(v) > 1},
        }
