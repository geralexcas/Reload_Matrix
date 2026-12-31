"""Identidad original de empresas archivadas para consulta de recepciones."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.sql import func

from app.core.database import Base


class CompanyArchive(Base):
    __tablename__ = "company_archives"
    __table_args__ = (UniqueConstraint("nit_original", "anio", name="uq_company_archive_nit_anio"),)

    company_id = Column(Integer, ForeignKey("companies.id"), primary_key=True)
    nit_original = Column(String(20), nullable=False)
    dv_original = Column(String(1), nullable=False)
    anio = Column(Integer, nullable=False)
    responsable = Column(String(255), nullable=False)
    motivo = Column(Text, nullable=False)
    archivado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
