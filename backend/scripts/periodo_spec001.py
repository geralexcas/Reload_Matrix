"""Diagnóstico predeterminado de solo lectura. Alta explícita por operador autorizado."""

import argparse
import json
from datetime import date, timedelta

from app.core.database import SessionLocal
from app.core.tenant_context import current_tenant_id
from app.models.sql.fiscal_period import FiscalPeriod
from app.services.accounting_diagnostic import diagnostico
from app.services.accounting_integrity import lock_company, utc_instant


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("empresa", type=int)
    parser.add_argument(
        "--crear-periodo", nargs=2, type=date.fromisoformat, metavar=("DESDE", "HASTA")
    )
    args = parser.parse_args()
    cid = args.empresa
    token = current_tenant_id.set(cid)
    try:
        with SessionLocal.begin() as db:
            if args.crear_periodo:
                desde, hasta = args.crear_periodo
                inicio = utc_instant(desde)
                fin = utc_instant(hasta + timedelta(days=1)) - timedelta(microseconds=1)
                lock_company(db, cid)
                if (
                    inicio > fin
                    or db.query(FiscalPeriod.id)
                    .filter(
                        FiscalPeriod.company_id == cid,
                        FiscalPeriod.start_date <= fin,
                        FiscalPeriod.end_date >= inicio,
                    )
                    .first()
                ):
                    parser.error("Fechas inválidas o período superpuesto")
                db.add(
                    FiscalPeriod(
                        company_id=cid, start_date=inicio, end_date=fin, is_closed=False
                    )
                )
                db.flush()
            report = diagnostico(db, cid)
        print(json.dumps(report, ensure_ascii=False, default=str, indent=2))
    finally:
        current_tenant_id.reset(token)


if __name__ == "__main__":
    main()
