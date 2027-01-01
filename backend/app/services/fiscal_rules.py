"""Políticas aprobadas por empresa. Una operación conserva la versión aplicada."""

from datetime import datetime
from decimal import Decimal
from app.models.sql.accounting_events import FiscalPolicy
from app.models.sql.company import Company
from app.services.accounting_integrity import BOGOTA, money, utc_instant

ZERO = Decimal("0.00")


def local_day(value):
    if not isinstance(value, datetime):
        return value
    return utc_instant(value).astimezone(BOGOTA).date()


def cutoff_day(value):
    if (
        isinstance(value, datetime)
        and value.tzinfo is None
        and value.time() == datetime.min.time()
    ):
        return value.date()
    return local_day(value)


def policy(db, cid, when):
    day = local_day(when)
    company = db.query(Company).filter_by(id=cid).one()
    rows = (
        db.query(FiscalPolicy)
        .filter(
            FiscalPolicy.company_id == cid,
            FiscalPolicy.starts <= day,
            (FiscalPolicy.ends.is_(None)) | (FiscalPolicy.ends >= day),
            FiscalPolicy.concept.in_(["IVA", "UVT", "RETENCIONES"]),
        )
        .all()
    )
    rules = {r.concept: r for r in rows}
    if len(rows) != len(rules):
        raise ValueError("Vigencias fiscales ambiguas")
    iva = rules["IVA"].parameters if "IVA" in rules else {}
    if company.estado_configuracion == "heredada" and company.responsable_iva is None:
        # Compatibilidad de lectura para empresas anteriores a la migración.
        responsabilidad = {"COMUN": True, "NO_RESPONSABLE": False}.get(company.regimen)
    else:
        responsabilidad = company.responsable_iva
    liable = iva.get("responsable", responsabilidad)
    if type(liable) is not bool:
        raise ValueError(
            "Configure la responsabilidad de IVA para la fecha de la operación"
        )
    ratio = Decimal(str(iva.get("descontable", 1 if liable else 0)))
    if not 0 <= ratio <= 1 or (not liable and ratio):
        raise ValueError("Proporción de IVA descontable inválida")
    uvt = (
        rules["UVT"].parameters["valor"]
        if "UVT" in rules
        else {2026: 52374}.get(day.year)
    )
    return dict(
        date=day.isoformat(),
        regime=company.regimen,
        responsible=liable,
        recoverable=str(ratio),
        uvt=uvt,
        versions={k: r.id for k, r in rules.items()},
        withholding=rules["RETENCIONES"].parameters if "RETENCIONES" in rules else None,
    )


def percentage(value):
    rate = Decimal(str(value or 0))
    if rate > 1:
        rate /= 100
    if rate not in (ZERO, Decimal(".19"), Decimal(".05")):
        raise ValueError("Tarifa sin configuración")
    return rate


def calculate(quantity, unit, discount, rate, profile, purchase=False):
    if quantity <= 0 or unit < 0 or discount < 0 or discount > quantity * unit:
        raise ValueError("Cantidad, precio o descuento inválido")
    rate = percentage(rate)
    if not purchase and rate and not profile["responsible"]:
        raise ValueError("No corresponde generar IVA")
    base = money(quantity * unit - discount)
    tax = money(base * rate)
    recoverable = money(tax * Decimal(profile["recoverable"])) if purchase else ZERO
    return base, tax, recoverable


def retentions(profile, partner, base, iva, purchase, concept):
    config = profile["withholding"]
    if not config or not config.get("agente" if purchase else "cliente_agente", False):
        return []
    result = []
    for rule in config.get("reglas", []):
        if rule["concepto"] != concept or partner not in rule["terceros"]:
            continue
        if not profile["uvt"]:
            raise ValueError("UVT no configurada para la vigencia")
        if base < Decimal(str(rule["min_uvt"])) * Decimal(str(profile["uvt"])):
            continue
        rate = Decimal(str(rule["tarifa"]))
        if not 0 < rate <= 1 or rule["base"] not in ("iva", "subtotal"):
            raise ValueError("Parámetros de retención inválidos")
        taxable = iva if rule["base"] == "iva" else base
        amount = money(taxable * rate)
        if amount:
            result.append(
                dict(
                    concept=concept,
                    partner=partner,
                    account=str(rule["cuenta"]),
                    base=str(taxable),
                    rate=str(rate),
                    amount=str(amount),
                    kind=rule["base"],
                )
            )
    return result
