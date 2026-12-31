"""Registro aditivo. Los documentos históricos no requieren vínculos ficticios."""

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)

from app.core.database import Base


class CompanyRow:
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)


def event_fk(field):
    return ForeignKeyConstraint(
        ["company_id", field], ["accounting_events.company_id", "accounting_events.id"]
    )


class AccountingEvent(CompanyRow, Base):
    __tablename__ = "accounting_events"
    __table_args__ = (
        UniqueConstraint("company_id", "kind", "request_key"),
        UniqueConstraint("company_id", "id"),
        event_fk("reversed_event_id"),
    )
    kind = Column(String(40), nullable=False)
    request_key = Column(String(120), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    source = Column(String(60), nullable=False)
    document_id = Column(Integer, nullable=False)
    effective_date = Column(Date, nullable=False)
    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    actor_id = Column(Integer, ForeignKey("users.id"))
    currency = Column(String(3), nullable=False, default="COP")
    reversed_event_id = Column(Integer)
    result = Column(JSON)


class EventLine(CompanyRow, Base):
    __tablename__ = "accounting_event_lines"
    __table_args__ = (
        event_fk("event_id"),
        UniqueConstraint("company_id", "event_id", "source_line"),
        UniqueConstraint("company_id", "id"),
        CheckConstraint(
            "amount > 0 AND reversed_amount >= 0 AND reversed_amount <= amount"
        ),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0"),
    )
    event_id = Column(Integer, nullable=False)
    source_line = Column(Integer, nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)
    unit_cost = Column(Numeric(18, 6))
    reversed_amount = Column(Numeric(18, 2), nullable=False, default=0)

    @property
    def reversible(self):
        return self.amount - self.reversed_amount


class PaymentApplication(CompanyRow, Base):
    __tablename__ = "accounting_applications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "account_id"],
            ["chart_of_accounts.company_id", "chart_of_accounts.id"],
        ),
        event_fk("event_id"),
        ForeignKeyConstraint(
            ["company_id", "line_id"],
            ["accounting_event_lines.company_id", "accounting_event_lines.id"],
        ),
        CheckConstraint("amount > 0"),
        UniqueConstraint("company_id", "event_id", "line_id", "method", "account_id"),
    )
    event_id = Column(Integer, nullable=False)
    line_id = Column(Integer, nullable=False)
    method = Column(String(32), nullable=False)
    account_id = Column(Integer, nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)


class PendingDispatch(CompanyRow, Base):
    __tablename__ = "accounting_dispatches"
    __table_args__ = (
        event_fk("event_id"),
        UniqueConstraint("company_id", "event_id", "destination"),
    )
    event_id = Column(Integer, nullable=False)
    destination = Column(String(60), nullable=False)
    payload = Column(JSON, nullable=False)
    sent = Column(Boolean, nullable=False, default=False)
    attempts = Column(Integer, nullable=False, default=0)


class FiscalPolicy(CompanyRow, Base):
    __tablename__ = "accounting_policies"
    __table_args__ = (
        UniqueConstraint("company_id", "concept", "starts"),
        CheckConstraint("ends IS NULL OR starts <= ends"),
    )
    concept = Column(String(80), nullable=False)
    starts = Column(Date, nullable=False)
    ends = Column(Date)
    parameters = Column(JSON, nullable=False)
    source = Column(String(255), nullable=False)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=False)


class AccountingRevision(CompanyRow, Base):
    __tablename__ = "accounting_revisions"
    __table_args__ = (UniqueConstraint("company_id"),)
    version = Column(Integer, nullable=False, default=0)


class PeriodClosure(CompanyRow, Base):
    __tablename__ = "accounting_closures"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "period_id"],
            ["fiscal_periods.company_id", "fiscal_periods.id"],
        ),
        UniqueConstraint("company_id", "period_id"),
    )
    period_id = Column(Integer, nullable=False)
    version = Column(Integer, nullable=False)
    closed_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    closed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
