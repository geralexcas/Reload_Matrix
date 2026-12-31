from decimal import Decimal as D
from app.models.sql.credit_debit_notes import CreditDebitNote
from app.services import sales
from app.services.document_ledger import now, post, move, wallet_move
from app.services.accounting_integrity import money, lock_company
from app.services.fiscal_rules import ZERO


def prepare(db, invoice, data, skip_id=None):
    if (
        not invoice.ledger
        or not invoice.ledger.get("entry")
        or invoice.status in ("DRAFT", "CANCELLED")
    ):
        raise ValueError("Factura sin origen contable conciliado")
    lines = {line["id"]: line for line in invoice.ledger["lines"]}
    committed = {}
    if data.note_type == "CREDIT":
        for note in (
            db.query(CreditDebitNote)
            .filter_by(
                company_id=invoice.company_id,
                original_invoice_id=invoice.id,
                note_type="CREDIT",
            )
            .filter(CreditDebitNote.estado_dian != "RECHAZADO")
        ):
            if note.id == skip_id:
                continue
            if not note.ledger:
                raise ValueError("Existe una nota histórica sin detalle conciliado")
            for line in note.ledger["lines"]:
                used = committed.setdefault(line["id"], [ZERO, ZERO, ZERO])
                used[0] += D(line["base"])
                used[1] += D(line["vat"])
                used[2] += D(line["quantity"])
    result = []
    for item in data.items:
        if item.invoice_item_id not in lines or any(
            l["id"] == item.invoice_item_id for l in result
        ):
            raise ValueError("Línea inexistente o repetida")
        original = lines[item.invoice_item_id]
        used_base, used_tax, used_qty = committed.get(
            item.invoice_item_id, (ZERO, ZERO, ZERO)
        )
        vat = money(item.base * D(original["rate"]))
        qty = item.recover_quantity
        if data.note_type == "CREDIT":
            remaining = D(original["base"]) - used_base
            if item.base > remaining or qty + used_qty > D(original["quantity"]):
                raise ValueError("Nota supera saldo reversible")
            remaining_tax = D(original["vat"]) - used_tax
            vat = remaining_tax if item.base == remaining else min(remaining_tax, vat)
        if qty and (
            data.note_type != "CREDIT"
            or not original["product"]
            or (original["serial"] and qty != 1)
        ):
            raise ValueError("Recuperación física inválida")
        result.append(
            dict(
                id=item.invoice_item_id,
                base=str(item.base),
                vat=str(vat),
                rate=original["rate"],
                quantity=str(qty),
            )
        )
    if data.amount != sum(D(x["base"]) + D(x["vat"]) for x in result):
        raise ValueError("Total de la nota difiere de sus líneas")
    return {"lines": result}


def resolve(db, cid, nid, accepted, evidence):
    from app.schemas.invoicing import CreditDebitNoteCreate

    lock_company(db, cid)
    note = (
        db.query(CreditDebitNote)
        .filter_by(company_id=cid, id=nid)
        .with_for_update()
        .one_or_none()
    )
    if note is None:
        raise ValueError("Nota inexistente")
    target = "ACEPTADO" if accepted else "RECHAZADO"
    if note.estado_dian in ("ACEPTADO", "RECHAZADO"):
        if note.estado_dian != target:
            raise ValueError("Respuesta DIAN definitiva")
        return note
    data = note.ledger
    if not data:
        raise ValueError("Falta conciliar la nota histórica")
    if note.estado_dian != "ENVIADO":
        raise ValueError("Registre primero el envío")
    if accepted:
        f = sales.locked(db, cid, note.original_invoice_id)
        check = CreditDebitNoteCreate(
            original_invoice_id=f.id,
            note_type=note.note_type,
            reason=note.reason,
            amount=note.amount,
            items=[
                dict(
                    invoice_item_id=line["id"],
                    base=line["base"],
                    recover_quantity=line["quantity"],
                )
                for line in data["lines"]
            ],
        )
        prepare(db, f, check, skip_id=note.id)
        sign = 1 if note.note_type == "CREDIT" else -1
        base = sum(D(l["base"]) for l in data["lines"])
        tax = sum(D(l["vat"]) for l in data["lines"])
        apply = min(note.amount, f.balance_due) if sign == 1 else note.amount
        favor = note.amount - apply
        ref = f"NOTE-{note.id}"
        rows = [
            ("4100", base * sign),
            ("2130", tax * sign),
            ("1130", -apply * sign),
            ("2150", -favor),
        ]
        if favor:
            wallet_move(db, f, favor, ref)
        for line in data["lines"]:
            orig = next(x for x in f.ledger["lines"] if x["id"] == line["id"])
            qty = D(line["quantity"])
            if qty:
                cost = D(orig["cost"]) / D(orig["quantity"])
                move(
                    db, cid, orig["product"], qty, "NOTE_RETURN", line["id"], cost, True
                )
                rows.extend([("1140", money(qty * cost)), ("6135", -money(qty * cost))])
        data = {
            **data,
            "entry": post(db, cid, ref, rows),
            "applied_at": now().isoformat(),
        }
        f.balance_due -= apply * sign
        f.status = (
            "PAID"
            if not f.balance_due
            else ("PARTIAL" if f.ledger["payments"] else "ISSUED")
        )
        f.ledger = {**f.ledger, "notes": [*f.ledger.get("notes", []), note.id]}
    note.ledger = {**data, "evidence": evidence}
    note.estado_dian = target
    db.flush()
    return note
