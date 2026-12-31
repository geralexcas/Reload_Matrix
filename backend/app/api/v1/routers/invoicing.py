from app.api.v1.accounting_request import financial_request
from fastapi import Header, APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from app.models.sql import company as company_model
from app.models.sql import user as user_model
from app.models.sql.invoicing import Invoice as inv_model, InvoiceItem as inv_item_model
from app.schemas import invoicing as inv_schema
from app.services import invoicing_service
from app.services import credit_debit_note_service as cdn_service
from app.core.database import get_db
from app.api.v1.deps import get_current_user, verify_company_membership, require_permission

router = APIRouter()


@router.post(
    "/", response_model=inv_schema.InvoiceResponse, status_code=status.HTTP_201_CREATED
)
def create_invoice(
    invoice: inv_schema.InvoiceCreate,
    company_id: int,
    company: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(get_current_user),
    permission: user_model.User = Depends(require_permission('invoicing','create')),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    # The plain invoice creation endpoint is deprecated.  All invoices must include items.
    # Enforce usage of the "/with-items/" endpoint.
    raise HTTPException(status_code=400, detail="Use POST /with-items/ to create invoices with items.")


@router.post(
    "/with-items/",
    response_model=inv_schema.InvoiceWithItemsResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invoice_with_items(
    invoice_with_items: inv_schema.InvoiceWithItemsCreate,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "create")),
    idempotency_key: str | None = Header(default=None, max_length=120),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = invoicing_service.InvoicingService(db)
    try:
        return financial_request(
            db, company_id, current_user.id, "invoice.create", idempotency_key,
            invoice_with_items.model_dump(mode="json"),
            lambda: service.create_invoice_with_items(invoice_with_items, company_id, commit=False),
            inv_schema.InvoiceWithItemsResponse, invoice_with_items.issue_date,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/", response_model=List[inv_schema.InvoiceResponse])
def read_invoices(
    company_id: int,
    skip: int = 0,
    limit: int = 100,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "read")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = invoicing_service.InvoicingService(db)
    return service.get_invoices(company_id, skip=skip, limit=limit)


@router.get("/{invoice_id}", response_model=inv_schema.InvoiceWithItemsResponse)
def read_invoice(
    invoice_id: int,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "read")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = invoicing_service.InvoicingService(db)
    db_invoice = service.get_invoice_with_items(invoice_id, company_id)
    if db_invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return db_invoice


@router.put("/{invoice_id}", response_model=inv_schema.InvoiceResponse)
def update_invoice(
    invoice_id: int,
    invoice: inv_schema.InvoiceCreate,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "update")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = invoicing_service.InvoicingService(db)
    db_invoice = service.update_invoice(invoice_id, invoice, company_id)
    if db_invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return db_invoice


@router.post("/{invoice_id}/cancel", response_model=inv_schema.InvoiceResponse)
def cancel_invoice(
    invoice_id: int,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "cancel")),
    refund: bool = False, recover: bool = False,
    idempotency_key: str | None = Header(default=None, max_length=120),
):
    """
    Cancel an invoice and reverse its effects (inventory, accounting, treasury)
    """
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = invoicing_service.InvoicingService(db)
    try:
        return financial_request(
            db, company_id, current_user.id, "invoice.cancel", idempotency_key, [invoice_id, refund, recover],
            lambda: service.cancel_invoice(invoice_id, company_id, commit=False, refund=refund, recover=recover),
            inv_schema.InvoiceResponse,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error cancelling invoice: {str(e)}"
        )


@router.post("/{invoice_id}/pay", response_model=inv_schema.InvoiceResponse)
def pay_invoice(
    invoice_id: int,
    payment_data: inv_schema.InvoicePayment,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "create")),
    idempotency_key: str | None = Header(default=None, max_length=120),
):
    """
    Mark a pending invoice as paid.
    Creates accounting entry (cash/bank debit, A/R credit) and registers treasury deposit.
    """
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = invoicing_service.InvoicingService(db)
    try:
        return financial_request(
            db, company_id, current_user.id, "invoice.payment", idempotency_key,
            [invoice_id, payment_data.model_dump(mode="json")],
            lambda: service.pay_invoice(invoice_id, company_id, payment_data.payment_method,
                                        payment_data.payment_account_id, amount_paid=payment_data.amount_paid, wallet=payment_data.wallet_amount_applied, advance=payment_data.as_advance, commit=False),
            inv_schema.InvoiceResponse,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error paying invoice: {str(e)}"
        )


# Credit / Debit Note endpoints
@router.post(
    "/credit-debit-notes/",
    response_model=inv_schema.CreditDebitNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_credit_debit_note(
    note_data: inv_schema.CreditDebitNoteCreate,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "create")),
    idempotency_key: str | None = Header(default=None, max_length=120),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = cdn_service.CreditDebitNoteService(db)
    try:
        return financial_request(db,company_id,current_user.id,"invoice.note",idempotency_key,
            note_data.model_dump(mode="json"),lambda:service.create_note(note_data,company_id,current_user.id),
            inv_schema.CreditDebitNoteResponse)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/credit-debit-notes/", response_model=List[inv_schema.CreditDebitNoteResponse]
)
def list_credit_debit_notes(
    company_id: int,
    skip: int = 0,
    limit: int = 100,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "read")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = cdn_service.CreditDebitNoteService(db)
    return service.get_notes(company_id, skip=skip, limit=limit)


@router.get(
    "/credit-debit-notes/{note_id}", response_model=inv_schema.CreditDebitNoteResponse
)
def get_credit_debit_note(
    note_id: int,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "read")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = cdn_service.CreditDebitNoteService(db)
    note = service.get_note_by_id(note_id, company_id)
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


@router.get(
    "/invoices/{invoice_id}/credit-debit-notes/",
    response_model=List[inv_schema.CreditDebitNoteResponse],
)
def get_notes_by_invoice(
    invoice_id: int,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "read")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = cdn_service.CreditDebitNoteService(db)
    return service.get_notes_by_invoice(invoice_id, company_id)


@router.post("/credit-debit-notes/{note_id}/generate-xml")
def generate_note_xml(
    note_id: int,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "create")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = cdn_service.CreditDebitNoteService(db)
    try:
        result = service.generate_xml_and_cufe(note_id, company_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return result


@router.post("/credit-debit-notes/{note_id}/send-to-dian")
def send_note_to_dian(
    note_id: int,
    company_id: int,
    company_dep: company_model.Company = Depends(verify_company_membership),
    db: Session = Depends(get_db),
    current_user: user_model.User = Depends(require_permission("invoicing", "create")),
):
    db_company = (
        db.query(company_model.Company)
        .filter(company_model.Company.id == company_id)
        .first()
    )
    if db_company is None:
        raise HTTPException(status_code=404, detail="Company not found")

    service = cdn_service.CreditDebitNoteService(db)
    try:
        result = service.send_to_dian(note_id, company_id, commit=True)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return result

@router.post("/credit-debit-notes/{note_id}/response", response_model=inv_schema.CreditDebitNoteResponse)
def register_note_response(note_id: int, data: inv_schema.NoteResponseEvidence, company_id: int,
                           company_dep=Depends(verify_company_membership), db: Session=Depends(get_db),
                           user=Depends(require_permission("invoicing","create")),
                           idempotency_key: str | None=Header(default=None,max_length=120)):
    from app.services.note_ledger import resolve
    try:
        return financial_request(db,company_id,user.id,"invoice.note_response",idempotency_key,
            [note_id,data.model_dump()],lambda:resolve(db,company_id,note_id,data.accepted,data.evidence),
            inv_schema.CreditDebitNoteResponse)
    except ValueError as exc:
        raise HTTPException(status_code=400,detail=str(exc)) from exc


@router.post("/{invoice_id}/publish",response_model=inv_schema.InvoiceWithItemsResponse)
def publish_invoice(invoice_id: int,company_id: int,company_dep=Depends(verify_company_membership),
                    db: Session=Depends(get_db), user=Depends(require_permission("invoicing","create")),
                    idempotency_key: str | None=Header(default=None,max_length=120)):
    service=invoicing_service.InvoicingService(db)
    try:
        return financial_request(db,company_id,user.id,"invoice.publish",idempotency_key,[invoice_id],
            lambda:service.publish_draft(invoice_id,company_id),inv_schema.InvoiceWithItemsResponse)
    except ValueError as exc:
        raise HTTPException(status_code=400,detail=str(exc)) from exc
