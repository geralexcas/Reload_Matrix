from sqlalchemy import Column, Integer, String, Date, Boolean, Enum, DateTime, Text, JSON, CheckConstraint
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.core.database import Base


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (CheckConstraint(
        "estado_configuracion IN ('pendiente', 'completada', 'heredada')",
        name="ck_company_estado_configuracion",
    ),)

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    nit = Column(
        String(20), unique=True, nullable=True, index=True
    )  # Colombian Tax ID
    dv = Column(String(1), nullable=False)  # Verification digit
    legal_representative = Column(String(255), nullable=False)
    address = Column(String(500))
    phone = Column(String(50))
    email = Column(String(255))
    logo_url = Column(String(500))  # Path to stored logo
    regimen = Column(
        Enum("COMUN", "SIMPLE", "ESPECIAL", "NO_RESPONSABLE", name="regimen_types"), default="COMUN"
    )
    fecha_inicio_actividades = Column(Date, nullable=False)
    resolucion_facturacion = Column(String(100))  # DIAN resolution number
    slogan = Column(String(255), nullable=True)
    website = Column(String(255), nullable=True)
    invoice_footer_note = Column(Text, nullable=True)
    repair_footer_note = Column(Text, nullable=True)
    estado_configuracion = Column(String(20), nullable=False, default="pendiente", server_default="pendiente")
    capacidades = Column(JSON, nullable=True)
    responsable_iva = Column(Boolean, nullable=True)
    version_configuracion = Column(Integer, nullable=False, default=1, server_default="1")
    revision_solicitada = Column(Boolean, nullable=False, default=False, server_default="false")
    configuracion_completada_en = Column(DateTime(timezone=True), nullable=True)
    configuracion_completada_por = Column(Integer, nullable=True)
    ultima_finalizacion_base = Column(Integer, nullable=True)
    is_active = Column(Boolean, default=True)
    is_trial = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    users = relationship("User", back_populates="company")

    def __repr__(self):
        return f"<Company(id={self.id}, name='{self.name}', nit='{self.nit}')>"
