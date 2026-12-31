from decimal import Decimal
from app.services.document_ledger import (
    account,
    cash_move,
    move,
    now,
    post,
    reverse,
    treasury_account,
)
from app.services.fiscal_rules import ZERO, policy, retentions


def issue(db, purchase):
    cid = purchase.company_id
    profile = policy(db, cid, purchase.purchase_date)
    held = retentions(
        profile,
        purchase.partner_id,
        purchase.subtotal,
        purchase.tax_amount,
        True,
        "BIENES",
    )
    rows = []
    stock = []
    remaining_discount = purchase.discount_amount
    for i, item in enumerate(purchase.items):
        base = item.line_total - item.tax_amount
        from app.services.accounting_integrity import money

        discount = (
            remaining_discount
            if i == len(purchase.items) - 1
            else money(
                purchase.discount_amount
                * base
                / (purchase.subtotal + purchase.discount_amount)
            )
            if purchase.discount_amount
            else ZERO
        )
        remaining_discount -= discount
        recover = money(item.tax_amount * Decimal(profile["recoverable"]))
        cost = base - discount + item.tax_amount - recover
        key = item.allocation or ("1140" if item.product_id else "5200")
        if cost < 0 or (bool(item.product_id) != (key == "1140")):
            raise ValueError("Imputación inválida para la compra")
        if account(db, cid, key).account_type not in ("ASSET", "EXPENSE", "COST"):
            raise ValueError("La compra requiere cuenta de activo o gasto")
        if item.product_id:
            unit = cost / item.quantity
            move(
                db, cid, item.product_id, item.quantity, "PURCHASE", item.id, unit, True
            )
            stock.append(
                dict(
                    id=item.id,
                    product=item.product_id,
                    quantity=str(item.quantity),
                    unit=str(unit),
                )
            )
        rows.extend([(key, cost), ("2408", recover)])
    balance = purchase.total_amount - sum(Decimal(r["amount"]) for r in held)
    if balance < 0:
        raise ValueError("Retención supera el total")
    rows.append(("2205", -balance))
    rows.extend((r["account"], -Decimal(r["amount"])) for r in held)
    je = post(db, cid, f"CP-{purchase.id:06d}", rows, purchase.purchase_date)
    purchase.status = "ISSUED" if balance else "PAID"
    purchase.ledger = dict(
        entry=je,
        stock=stock,
        payments=[],
        profile=profile,
        retentions=held,
        due=str(balance),
    )


def pay(db, purchase, payment, account_id=None):
    cid = purchase.company_id
    data = purchase.ledger
    if not data or purchase.status not in ("ISSUED", "PARTIAL", "OVERDUE"):
        raise ValueError("Compra sin saldo conciliado")
    amount = payment.amount
    balance = Decimal(data["due"])
    if not ZERO < amount <= balance:
        raise ValueError("Pago superior al saldo o inválido")
    method = payment.payment_method
    obj = (
        None
        if method == "CREDIT_CARD"
        else treasury_account(db, cid, method, account_id)
    )
    ref = f"CP-PAY-{payment.id}"
    je = post(
        db,
        cid,
        ref,
        [("2205", amount), (obj.linked_account_id if obj else "2140", -amount)],
        payment.payment_date,
    )
    tx = cash_move(db, cid, obj, -amount, ref, je) if obj else None
    purchase.ledger = {
        **data,
        "due": str(balance - amount),
        "payments": [
            *data["payments"],
            dict(
                id=payment.id,
                entry=je,
                tx=tx,
                method=method,
                account=obj.id if obj else None,
                amount=str(amount),
            ),
        ],
    }
    purchase.status = "PARTIAL" if balance > amount else "PAID"


def cancel(db, purchase, refund):
    data = purchase.ledger
    cid = purchase.company_id
    if purchase.status == "CANCELLED":
        return
    if purchase.status == "DRAFT":
        purchase.status = "CANCELLED"
        return
    if not data:
        raise ValueError("Conciliar la compra histórica antes de anular")
    for line in data["stock"]:
        move(
            db,
            cid,
            line["product"],
            -Decimal(line["quantity"]),
            "PURCHASE_RETURN",
            line["id"],
            Decimal(line["unit"]),
            True,
        )
    reverse(db, cid, data["entry"])
    for payment in data["payments"]:
        if not payment["tx"] and refund:
            raise ValueError("Confirme la devolución de tarjeta mediante su soporte")
        if payment["tx"] and refund:
            je = reverse(db, cid, payment["entry"])
            obj = treasury_account(db, cid, payment["method"], payment["account"])
            cash_move(
                db,
                cid,
                obj,
                Decimal(payment["amount"]),
                f"CP-REFUND-{payment['id']}",
                je,
            )
        else:
            amount = Decimal(payment["amount"])
            post(
                db,
                cid,
                f"CP-RECEIVABLE-{payment['id']}",
                [("111020", amount), ("2205", -amount)],
            )
    purchase.status = "CANCELLED"
    purchase.ledger = {**data, "due": "0.00", "cancelled": now().isoformat()}
