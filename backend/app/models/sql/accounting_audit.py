"""Historial del centro de control por empresa."""

from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from app.core.database import Base
from app.models.sql.accounting_events import CompanyRow


def tenant_fk(field, table):
    return ForeignKeyConstraint(
        ["company_id", field], [f"{table}.company_id", f"{table}.id"]
    )


class AuditRun(CompanyRow, Base):
    __tablename__ = "accounting_audit_runs"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("company_id", "request_key"),
        tenant_fk("period_id", "fiscal_periods"),
        Index(
            "ix_accounting_audit_run_scope",
            "company_id",
            "period_id",
            "cutoff",
            "state",
        ),
    )
    period_id = Column(Integer, nullable=False)
    cutoff = Column(Date, nullable=False)
    request_key = Column(String(120), nullable=False)
    revision = Column(Integer)
    rules = Column(String(20), nullable=False)
    metadata_snapshot = Column(JSON)
    state = Column(String(20), nullable=False, default="queued")
    actor_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))


class AuditResult(CompanyRow, Base):
    __tablename__ = "accounting_audit_results"
    __table_args__ = (
        tenant_fk("run_id", AuditRun.__tablename__),
        UniqueConstraint("company_id", "run_id", "control"),
    )
    run_id = Column(Integer, nullable=False)
    control = Column(String(3), nullable=False)
    state = Column(String(22), nullable=False)
    detail = Column(Text, nullable=False)
    tested = Column(Integer, nullable=False)


class AuditFinding(CompanyRow, Base):
    __tablename__ = "accounting_audit_findings"
    __table_args__ = (
        UniqueConstraint("company_id", "id"),
        UniqueConstraint("company_id", "period_id", "cutoff", "control", "dimension"),
        tenant_fk("period_id", "fiscal_periods"),
        Index(
            "ix_accounting_audit_findings_filter",
            "company_id",
            "period_id",
            "state",
            "severity",
        ),
    )
    period_id = Column(Integer, nullable=False)
    cutoff = Column(Date, nullable=False)
    control = Column(String(3), nullable=False)
    dimension = Column(String(180), nullable=False)
    severity = Column(String(12), nullable=False)
    state = Column(String(22), nullable=False, default="open")
    version = Column(Integer, nullable=False, default=1)
    evidence = Column(JSON, nullable=False)
    assignee = Column(Integer, ForeignKey("users.id"))
    requested_by = Column(Integer, ForeignKey("users.id"))
    justified_until = Column(Date)


class AuditObservation(CompanyRow, Base):
    __tablename__ = "accounting_audit_observations"
    __table_args__ = (
        tenant_fk("finding_id", AuditFinding.__tablename__),
        tenant_fk("run_id", AuditRun.__tablename__),
        UniqueConstraint("company_id", "finding_id", "run_id"),
    )
    finding_id = Column(Integer, nullable=False)
    run_id = Column(Integer, nullable=False)
    evidence = Column(JSON, nullable=False)


class AuditAction(CompanyRow, Base):
    __tablename__ = "accounting_audit_actions"
    __table_args__ = (tenant_fk("finding_id", AuditFinding.__tablename__),)
    finding_id = Column(Integer, nullable=False)
    log_id = Column(Integer, ForeignKey("audit_logs.id"))
    actor_id = Column(Integer, ForeignKey("users.id"))
    kind = Column(String(24), nullable=False)
    detail = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AuditCloseEvidence(CompanyRow, Base):
    __tablename__ = "accounting_audit_closes"
    __table_args__ = (
        tenant_fk("run_id", AuditRun.__tablename__),
        UniqueConstraint("company_id", "closure_id"),
    )
    closure_id = Column(Integer, ForeignKey("accounting_closures.id"), nullable=False)
    run_id = Column(Integer, nullable=False)
