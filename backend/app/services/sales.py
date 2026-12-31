"""Un solo flujo para venta directa, reparación, cobro y reversión."""

from decimal import Decimal as D
from app.models.sql.invoicing import Invoice, InvoiceItem
from app.models.sql.repair import RepairOrder
from app.services.accounting_integrity import validate_totals, lock_company, money
from app.services.fiscal_rules import calculate, policy, percentage, retentions, ZERO
from app.services.document_ledger import (
    collect,
    partner,
    move,
    post,
    reverse,
    now,
    cash_move,
    wallet_move,
    treasury_account,
)


def issue(service, data, cid, repair_lines=None, existing=None):
    db = service.db
    lock_company(db, cid)
    if data.invoice_type == "PURCHASE":
        raise ValueError("Registre las compras en el módulo de compras")
    partner(db, cid, data.partner_id)
    profile = policy(db, cid, data.issue_date)
    validate_totals(
        [i.line_total for i in data.items], data.total_amount, data.currency
    )
    if data.status in ("CANCELLED", "PARTIAL") or (
        data.status == "PAID" and not data.is_paid
    ):
        raise ValueError("El estado de pago se deriva de los cobros")
    draft = (
        data.status == "DRAFT" and not data.is_paid and not data.wallet_amount_applied
    )
    order = None
    if data.repair_id:
        order = (
            db.query(RepairOrder)
            .filter_by(company_id=cid, id=data.repair_id, partner_id=data.partner_id)
            .with_for_update()
            .first()
        )
        if not order or order.status == "CANCELLED" or order.invoice_id or draft:
            raise ValueError("Orden no disponible para facturar")
        if repair_lines is None:
            repair_lines = sorted(
                (
                    r
                    for r in order.items
                    if r.item_type != "CUSTODY"
                    and (r.item_type or r.product_id or r.unit_cost)
                ),
                key=lambda r: r.id,
            )
        if len(data.items) != len(repair_lines):
            raise ValueError("Los conceptos no coinciden con la orden")
    number = data.invoice_number
    if not number or number.startswith("INV-17"):
        number = service.generate_invoice_number(cid, data.invoice_type)
    f = Invoice(
        company_id=cid,
        invoice_number=number,
        invoice_type=data.invoice_type,
        partner_id=data.partner_id,
        issue_date=data.issue_date,
        due_date=data.due_date,
        currency=data.currency,
        total_amount=data.total_amount,
        status="DRAFT" if draft else "ISSUED",
        estado_dian="NO_APLICA" if data.invoice_type == "CUENTA_COBRO" else "BORRADOR",
        amount_received=ZERO,
        change_due=ZERO,
    )
    lines = []
    for pos, item in enumerate(data.items):
        origin = repair_lines[pos] if order else None
        if origin and (
            item.product_id != origin.product_id or item.quantity != origin.quantity
        ):
            raise ValueError("Repuesto diferente al registrado")
        covered = bool(
            order
            and (order.warranty_applied or origin.warranty_status == "IN_WARRANTY")
        )
        if covered and item.line_total:
            raise ValueError("No se puede cobrar una garantía cubierta")
        base, tax, _ = calculate(
            item.quantity, item.unit_price, item.discount, item.tax_rate, profile
        )
        if item.tax_amount != tax or item.line_total != base + tax:
            raise ValueError("IVA o total del renglón incorrecto")
        treatment = item.tax_treatment or ("GRAVADO" if item.tax_rate else "NO_GRAVADO")
        if treatment not in ("GRAVADO", "EXENTO", "EXCLUIDO", "NO_GRAVADO") or (
            treatment == "GRAVADO"
        ) != bool(item.tax_rate):
            raise ValueError("Tratamiento de IVA incompatible con la tarifa")
        row = InvoiceItem(**item.model_dump(exclude={"tax_treatment"}))
        if existing is None:
            f.items.append(row)
        lines.append(
            dict(
                base=str(base),
                vat=str(tax),
                rate=str(percentage(item.tax_rate)),
                treatment=treatment,
                product=item.product_id,
                quantity=str(item.quantity),
                serial=item.serial_number,
                covered=covered,
                repair_line=origin.id if origin else None,
                kind=(origin.item_type if origin else None)
                or ("PART" if item.product_id else "SERVICE"),
            )
        )
    if existing is not None:
        f = existing
        f.status = "ISSUED"
    db.add(f)
    db.flush()
    for line, row in zip(lines, f.items):
        line["id"] = row.id
    f.ledger = dict(
        profile=profile, lines=lines, payments=[], order=data.repair_id, retentions=[]
    )
    if draft:
        db.flush()
        return f
    total_base = sum(D(l["base"]) for l in lines)
    tax = f.total_amount - total_base
    retained = retentions(
        profile, f.partner_id, total_base, tax, False, data.tax_concept
    )
    f.balance_due = f.total_amount - sum(D(r["amount"]) for r in retained)
    if f.balance_due < 0:
        raise ValueError("Retenciones superiores al total")
    rows = [("1130", f.balance_due), ("4100", -total_base), ("2130", -tax)]
    rows.extend((r["account"], D(r["amount"])) for r in retained)
    for pos, line in enumerate(lines):
        origin = repair_lines[pos] if order else None
        qty = D(line["quantity"])
        consumed = D(origin.consumed_quantity or 0) if origin else ZERO
        if not ZERO <= consumed <= qty:
            raise ValueError("Consumo previo inválido")
        cost = ZERO
        if line["product"]:
            if consumed and origin.actual_cost is None:
                raise ValueError("Falta costo histórico del consumo")
            if qty > consumed:
                unit = move(
                    db, cid, line["product"], consumed - qty, "SALE", line["id"]
                )
                cost = money(unit * (qty - consumed))
            cost += money((origin.actual_cost or ZERO) * consumed) if origin else ZERO
            new_cost = cost - (
                money(origin.actual_cost * consumed) if consumed else ZERO
            )
            rows.extend([("6135", new_cost), ("1140", -new_cost)])
        elif origin and origin.actual_cost:
            cost = money(origin.actual_cost * qty)
            rows.extend(
                [
                    ("6135", cost),
                    ("2205" if line["kind"] == "EXTERNAL" else "2110", -cost),
                ]
            )
        line["cost"] = str(cost)
        line["consumed"] = str(consumed)
        line["consumed_cost"] = str(
            money(origin.actual_cost * consumed) if consumed else ZERO
        )
    ref = ("WRN" if order and order.warranty_applied else "INV") + f"-{f.id:06d}"
    entry = post(db, cid, ref, rows, data.issue_date)
    f.ledger = {**f.ledger, "lines": lines, "entry": entry, "retentions": retained}
    if order:
        order.invoice_id = f.id
        order.total_amount = f.total_amount
    if not f.balance_due:
        if data.amount_paid or data.wallet_amount_applied:
            raise ValueError("La orden no tiene saldo")
        f.status = "PAID"
    elif data.is_paid or data.wallet_amount_applied:
        collect(
            db,
            f,
            data.payment_method,
            data.payment_account_id,
            data.amount_paid if data.is_paid else ZERO,
            data.wallet_amount_applied,
            data.as_advance,
        )
    db.flush()
    return f


def locked(db, cid, invoice_id):
    lock_company(db, cid)
    f = (
        db.query(Invoice)
        .filter_by(company_id=cid, id=invoice_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not f:
        raise ValueError("Factura inexistente")
    return f


def cancel(db, cid, invoice_id, refund=True, recover=True):
    f = locked(db, cid, invoice_id)
    if f.status == "CANCELLED":
        return f
    if f.estado_dian == "ACEPTADO":
        raise ValueError("Use nota crédito para una factura aceptada")
    data = f.ledger
    if not data:
        raise ValueError("Conciliar los vínculos históricos antes de anular")
    if data.get("notes"):
        raise ValueError("Factura con notas aplicadas")
    reversals = []
    if f.status != "DRAFT":
        for payment in reversed(data["payments"]):
            je = reverse(db, cid, payment["entry"])
            reversals.append(je)
            net = D(payment["net"])
            if net and refund:
                obj = treasury_account(db, cid, payment["method"], payment["account"])
                cash_move(db, cid, obj, -net, f"REV-PAY-{payment['tx']}", je)
            elif net:
                obj = treasury_account(db, cid, payment["method"], payment["account"])
                post(
                    db,
                    cid,
                    f"FAVOR-{payment['tx']}",
                    [(obj.linked_account_id, net), ("2150", -net)],
                )
                wallet_move(db, f, net, "Saldo por anulación")
            delta = D(payment["wallet"])
            if delta:
                wallet_move(db, f, -delta, "Reversión", payment["wallet_id"])
        reversals.append(reverse(db, cid, data["entry"]))
        for line in data["lines"]:
            if not line["product"]:
                continue
            qty = D(line["quantity"])
            cost = D(line["cost"])
            if recover:
                move(
                    db,
                    cid,
                    line["product"],
                    qty,
                    "RETURN",
                    line["id"],
                    cost / qty,
                    True,
                )
                previously = D(line.get("consumed_cost", 0))
                if previously:
                    post(
                        db,
                        cid,
                        f"REC-CONSUMED-{line['id']}",
                        [("1140", previously), ("6135", -previously)],
                    )
            else:
                cost -= D(line.get("consumed_cost", 0))
                post(db, cid, f"NO-REC-{line['id']}", [("6135", cost), ("1140", -cost)])
    f.status = "CANCELLED"
    f.balance_due = ZERO
    f.ledger = {
        **data,
        "cancelled": now().isoformat(),
        "reversals": reversals,
        "refund": refund,
        "recovered": recover,
    }
    db.flush()
    return f
