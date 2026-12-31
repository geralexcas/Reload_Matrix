from fastapi import HTTPException

from app.services.accounting_operation import OperationConflict, execute_operation


def financial_request(
    db, company_id, actor, kind, key, payload, action, schema, when=None
):
    def apply():
        row = action()
        db.flush()
        rows = row if isinstance(row, list) else [row]
        results = []
        for item in rows:
            db.refresh(item)
            results.append(
                schema.model_validate(item, from_attributes=True).model_dump(
                    mode="json"
                )
            )
        return rows[0].id, results if isinstance(row, list) else results[0], {}

    try:
        return execute_operation(db, company_id, actor, kind, key, payload, apply, when)
    except OperationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
