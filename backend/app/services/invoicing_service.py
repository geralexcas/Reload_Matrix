from app.services import sales
from sqlalchemy.orm import Session
from typing import List, Optional
from app.models.sql.invoicing import Invoice, InvoiceResolution
from app.schemas import invoicing as inv_schema
from decimal import Decimal


class InvoicingService:
    def __init__(self, db: Session):
        self.db = db

    def generate_invoice_number(self, company_id: int, invoice_type: str = "SALE") -> str:
        """Generate the next invoice number atomically.

        This method acquires a row‑level lock on the active ``InvoiceResolution`` for the
        given company and ``invoice_type``. If none exists it creates one using an
        ``INSERT`` that may raise ``IntegrityError`` under concurrent load – we catch
        that error, rollback, and fetch the existing resolution instead. This
        eliminates the TOCTOU race where two transactions could create duplicate
        ``InvoiceResolution`` rows.
        """
        # Try to fetch the active resolution with a lock
        resolution = (
            self.db.query(InvoiceResolution)
            .filter(
                InvoiceResolution.company_id == company_id,
                InvoiceResolution.resolution_type == invoice_type,
                InvoiceResolution.is_active == True,
            )
            .with_for_update()
            .first()
        )

        if not resolution:
            # No active resolution – attempt to create the default one
            resolution = InvoiceResolution(
                company_id=company_id,
                resolution_type=invoice_type,
                prefix="INV-",
                start_number=1,
                current_number=1,
                is_active=True,
            )
            self.db.add(resolution)
            try:
                self.db.flush()
            except Exception as e:
                # Likely an IntegrityError from a concurrent INSERT – fetch the existing row
                self.db.rollback()
                resolution = (
                    self.db.query(InvoiceResolution)
                    .filter(
                        InvoiceResolution.company_id == company_id,
                        InvoiceResolution.resolution_type == invoice_type,
                        InvoiceResolution.is_active == True,
                    )
                    .with_for_update()
                    .first()
                )
                if not resolution:
                    # Re‑raise if we still cannot obtain a resolution
                    raise e

        # Ensure we have not exceeded the defined range
        if resolution.end_number is not None and resolution.current_number > resolution.end_number:
            raise ValueError(
                f"Se ha agotado el rango de numeración de facturas ({resolution.current_number} > {resolution.end_number}) "
                f"para la resolución {resolution.prefix}. Configure una nueva resolución de facturación."
            )

        # Allocate the next number
        next_number = resolution.current_number
        formatted_number = f"{resolution.prefix}{next_number:08d}"
        # Increment the counter for the next call
        resolution.current_number += 1
        self.db.flush()
        return formatted_number


    def create_invoice(
        self, invoice: inv_schema.InvoiceCreate, company_id: int
    ) -> Invoice:
        """Legacy invoice creation – disabled.

        The original implementation created an invoice without deducting
        inventory, leading to data inconsistency. It is now deliberately
        disabled. Use ``create_invoice_with_items`` which performs the full
        workflow (stock deduction, accounting, treasury handling).
        """
        raise ValueError(
            "`create_invoice` is deprecated because it does not handle inventory. "
            "Use `create_invoice_with_items` instead."
        )

    def _finish(self, action, commit):
        try:
            invoice = action()
            self.db.flush()
            if commit:
                self.db.commit()
            return invoice
        except Exception:
            self.db.rollback()
            raise

    def create_invoice_with_items(self, invoice_with_items, company_id, *, commit=True, repair_lines=None):
        return self._finish(lambda: sales.issue(self,invoice_with_items,company_id,repair_lines),commit)

    def _enrich_invoice(self, invoice: Invoice) -> dict:
        """Return a dict representation of the invoice with partner fields included."""
        data = {
            "id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "invoice_type": invoice.invoice_type,
            "partner_id": invoice.partner_id,
            "issue_date": invoice.issue_date,
            "due_date": invoice.due_date,
            "total_amount": invoice.total_amount,
            "balance_due": invoice.balance_due, "amount_received": invoice.amount_received,
            "change_due": invoice.change_due,
            "currency": invoice.currency,
            "status": invoice.status,
            "cufe": invoice.cufe,
            "xml_ubl": invoice.xml_ubl,
            "estado_dian": invoice.estado_dian,
            "motivo_rechazo": invoice.motivo_rechazo,
            "company_id": invoice.company_id,
            "created_at": invoice.created_at,
            "updated_at": invoice.updated_at,
            # Partner info
            "partner_name": invoice.partner.name if invoice.partner else None,
            "partner_nit": invoice.partner.nit if invoice.partner else None,
            "partner_address": invoice.partner.address if invoice.partner else None,
            "partner_phone": invoice.partner.phone if invoice.partner else None,
        }
        # Calculate subtotal and vat_amount from items; also include items list
        subtotal = Decimal("0.00")
        vat_amount = Decimal("0.00")
        items_list = []
        if hasattr(invoice, "items") and invoice.items:
            for item in invoice.items:
                line_sub = (item.quantity * item.unit_price) - item.discount
                subtotal += line_sub
                vat_amount += item.tax_amount
                items_list.append({
                    "id": item.id,
                    "invoice_id": item.invoice_id,
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "discount": item.discount,
                    "tax_rate": item.tax_rate,
                    "tax_amount": item.tax_amount,
                    "line_total": item.line_total,
                    "product_id": item.product_id,
                    "serial_number": item.serial_number,
                })
        data["subtotal"] = subtotal if subtotal else invoice.total_amount
        data["vat_amount"] = vat_amount
        data["items"] = items_list
        return data

    def get_invoices(
        self, company_id: int, skip: int = 0, limit: int = 100
    ) -> List[Invoice]:
        invoices = (
            self.db.query(Invoice)
            .filter(Invoice.company_id == company_id)
            .offset(skip)
            .limit(limit)
            .all()
        )
        return [self._enrich_invoice(inv) for inv in invoices]

    def get_invoice_by_id(self, invoice_id: int, company_id: int) -> Optional[Invoice]:
        return (
            self.db.query(Invoice)
            .filter(
                Invoice.id == invoice_id,
                Invoice.company_id == company_id,
            )
            .first()
        )

    def get_invoice_with_items(
        self, invoice_id: int, company_id: int
    ) -> Optional[dict]:
        invoice = self.get_invoice_by_id(invoice_id, company_id)
        if invoice:
            # Eager load the items
            self.db.refresh(invoice, attribute_names=["items"])
            return self._enrich_invoice(invoice)
        return None

    def update_invoice(
        self, invoice_id: int, invoice: inv_schema.InvoiceCreate, company_id: int
    ) -> Optional[Invoice]:
        db_invoice = self.get_invoice_by_id(invoice_id, company_id)
        if db_invoice:
            if db_invoice.status != "DRAFT" or invoice.status != "DRAFT":
                raise ValueError("No se puede modificar una factura causada ni publicar desde edición")
            if db_invoice.total_amount != invoice.total_amount:
                raise ValueError("El total se deriva de los conceptos")
            db_invoice.due_date = invoice.due_date
            self.db.commit()
        return db_invoice

    def delete_invoice(self, invoice_id: int, company_id: int) -> bool:
        raise ValueError(
            "La eliminación directa de facturas no está permitida. "
            "Use cancel_invoice() para anular la factura en su lugar."
        )

    def publish_draft(self, invoice_id, company_id):
        invoice = sales.locked(self.db, company_id, invoice_id)
        if invoice.status != "DRAFT" or not invoice.ledger:
            raise ValueError("Factura sin borrador conciliado")
        profile_lines = {line["id"]: line for line in invoice.ledger["lines"]}
        data = inv_schema.InvoiceWithItemsCreate(
            invoice_number=invoice.invoice_number, invoice_type=invoice.invoice_type,
            partner_id=invoice.partner_id, issue_date=invoice.issue_date, due_date=invoice.due_date,
            status="ISSUED", currency=invoice.currency, total_amount=invoice.total_amount,
            items=[
                inv_schema.InvoiceItemCreate(
                    **inv_schema.InvoiceItemCreate.model_validate(item,from_attributes=True).model_dump(
                       exclude={"tax_treatment"}), tax_treatment=profile_lines[item.id]["treatment"]
                ) for item in invoice.items
            ],
        )
        return self._finish(lambda: sales.issue(self,data,company_id,existing=invoice),False)

    def cancel_invoice(self, invoice_id, company_id, *, commit=True, refund=True, recover=True):
        return self._finish(lambda: sales.cancel(self.db,company_id,invoice_id,refund,recover),commit)

    def pay_invoice(self, invoice_id, company_id, payment_method, payment_account_id=None,
                    *, amount_paid=None, wallet=0, advance=False, commit=True):
        def pay():
            f=sales.locked(self.db,company_id,invoice_id)
            sales.collect(self.db,f,payment_method,payment_account_id,amount_paid,wallet,advance)
            return f
        return self._finish(pay,commit)
