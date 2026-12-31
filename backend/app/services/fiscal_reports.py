from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from app.models.sql.accounting.journal_entry import JournalEntry
from app.models.sql.credit_debit_notes import CreditDebitNote
from app.models.sql.invoicing import Invoice
from app.models.sql.purchases import Purchase
from app.services.fiscal_rules import ZERO, cutoff_day, local_day


def in_range(value, start, end):
    day = local_day(value)
    return (not start or day >= cutoff_day(start)) and (
        not end or day <= cutoff_day(end)
    )


def documents(db, cid, sales, start, end):
    invoices = (
        db.query(Invoice)
        .filter_by(company_id=cid, invoice_type="SALE" if sales else "PURCHASE")
        .all()
    )
    purchases = [] if sales else db.query(Purchase).filter_by(company_id=cid).all()
    # Deduplicar soportes de proveedor identificables, dando prioridad al módulo de compras.
    keys = {(p.partner_id, p.purchase_number) for p in purchases if p.status != "DRAFT"}
    originals = [i for i in invoices if (i.partner_id, i.invoice_number) not in keys]
    for doc in [*originals, *purchases]:
        if doc.status == "DRAFT":
            continue
        data = doc.ledger or {}
        if doc.status == "CANCELLED" and not data.get("cancelled"):
            continue
        if isinstance(doc, Invoice):
            date, number = doc.issue_date, doc.invoice_number
        else:
            date, number = doc.purchase_date, doc.purchase_number
        if in_range(date, start, end):
            yield doc, number, date, doc.items, 1, data.get("retentions", []), None
        if data.get("cancelled"):
            cancelled = datetime.fromisoformat(data["cancelled"])
            if in_range(cancelled, start, end):
                yield (
                    doc,
                    f"REV-{number}",
                    cancelled,
                    doc.items,
                    -1,
                    data.get("retentions", []),
                    None,
                )
    for note in db.query(CreditDebitNote).filter_by(
        company_id=cid, estado_dian="ACEPTADO"
    ):
        data = note.ledger or {}
        if not data.get("applied_at") or note.original_invoice_id not in {
            i.id for i in originals
        }:
            continue
        date = datetime.fromisoformat(data["applied_at"])
        if not in_range(date, start, end):
            continue
        items = [
            SimpleNamespace(
                tax_rate=Decimal(l["rate"]),
                tax_amount=Decimal(l["vat"]),
                line_total=Decimal(l["base"]) + Decimal(l["vat"]),
            )
            for l in data["lines"]
        ]
        yield (
            note.original_invoice,
            note.note_number,
            date,
            items,
            -1 if note.note_type == "CREDIT" else 1,
            [],
            note.id,
        )


def book(service, cid, sales, start, end):
    entries = []
    total = {
        k: ZERO
        for k in (
            "total_base_iva_19",
            "total_iva_19",
            "total_base_iva_5",
            "total_iva_5",
            "total_base_no_iva",
            "total_iva",
            "total_retencion_iva",
            "total_retencion_fuente",
            "total_facturas",
            "total_compras",
            "total_iva_descontable",
            "total_descontable_19",
            "total_descontable_5",
        )
    }
    for doc, number, date, items, sign, holds, note_id in documents(
        service.db, cid, sales, start, end
    ):
        tax = service._get_invoice_tax_breakdown(
            SimpleNamespace(
                items=items,
                total_amount=sum(i.line_total for i in items)
                if items
                else doc.total_amount,
            )
        )
        values = {k: v * sign for k, v in tax.items()}
        for k, v in values.items():
            if k != "total_iva":
                total["total_" + k] += v
        total["total_iva"] += values["total_iva"]
        if not sales:
            profile = (doc.ledger or {}).get("profile", {})
            # El IVA histórico soportado sigue visible. La recuperabilidad requiere conciliación.
            recover = Decimal(profile.get("recoverable", "0"))
            from app.services.accounting_integrity import money

            for item in items:
                amount = money(item.tax_amount * recover) * sign
                total["total_iva_descontable"] += amount
                rate = service._parse_tax_rate(item.tax_rate)
                if rate == Decimal(".19"):
                    total["total_descontable_19"] += amount
                if rate == Decimal(".05"):
                    total["total_descontable_5"] += amount
        reteiva = sum(
            (Decimal(r["amount"]) * sign for r in holds if r["kind"] == "iva"), ZERO
        )
        retefuente = sum(
            (Decimal(r["amount"]) * sign for r in holds if r["kind"] != "iva"), ZERO
        )
        net = (
            (sum(i.line_total for i in items) if note_id else doc.total_amount) * sign
            - reteiva
            - retefuente
        )
        total["total_retencion_iva"] += reteiva
        total["total_retencion_fuente"] += retefuente
        total["total_facturas" if sales else "total_compras"] += net
        entries.append(
            dict(
                **values,
                invoice_id=doc.id,
                invoice_number=number,
                invoice_date=date,
                note_id=note_id,
                partner_name=doc.partner.name if doc.partner else "",
                partner_nit=doc.partner.nit if doc.partner else None,
                partner_responsibility=doc.partner.responsibility_fiscal
                if doc.partner
                else None,
                base_retencion=values["base_iva_19"] + values["base_iva_5"],
                retencion_iva=reteiva,
                retencion_fuente=retefuente,
                total_invoice=net,
                estado_dian=getattr(doc, "estado_dian", None),
            )
        )
    from app.models.sql.company import Company

    company = service.db.query(Company).filter_by(id=cid).one()
    total["num_facturas"] = len(entries)
    if not sales:
        total["total_facturas"] = total["total_compras"]
    return dict(
        company_id=cid,
        company_name=company.name,
        company_nit=company.nit,
        company_dv=company.dv,
        date_from=start,
        date_to=end,
        entries=sorted(
            entries, key=lambda r: (local_day(r["invoice_date"]), r["invoice_number"])
        ),
        totals=total,
    )


def withholding(db, cid, start, end):
    result = []
    incomplete = []
    for is_sale in (True, False):
        for doc, number, when, _, sign, holds, _ in documents(
            db, cid, is_sale, start, end
        ):
            data = doc.ledger or {}
            if data.get("profile", {}).get("withholding") is None:
                incomplete.append(number)
            for rule in holds:
                ref = data.get("entry") if sign == 1 else None
                entry = (
                    db.query(JournalEntry)
                    .filter_by(company_id=cid, id=ref, is_posted=True)
                    .first()
                    if ref
                    else None
                )
                if sign == 1 and (
                    not entry
                    or not any(
                        l.account.code == rule["account"]
                        and (l.debit_amount - l.credit_amount)
                        == Decimal(rule["amount"]) * (1 if is_sale else -1)
                        for l in entry.lines
                    )
                ):
                    incomplete.append(number)
                result.append(
                    {
                        **rule,
                        "amount": str(Decimal(rule["amount"]) * sign),
                        "direction": "SUFRIDA" if is_sale else "PRACTICADA",
                        "document": number,
                        "date": local_day(when),
                        "entry_id": ref,
                    }
                )
    return dict(
        company_id=cid,
        entries=result,
        incomplete_documents=sorted(set(incomplete)),
        status="INCOMPLETO" if incomplete else "BORRADOR",
        usable_as_final=False,
    )
