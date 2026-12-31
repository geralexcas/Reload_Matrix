"""Atenciones de 2027 vinculadas a recepciones de la empresa archivada."""

import sqlalchemy as sa

from app.core.database import Base


class AtencionHistorica(Base):
    __tablename__ = "repair_historical_events"

    id = sa.Column(sa.Integer, primary_key=True)
    company_id = sa.Column(sa.Integer, sa.ForeignKey("companies.id"), nullable=False)
    actor_id = sa.Column(sa.Integer, sa.ForeignKey("users.id"), nullable=False)
    orden_original_id = sa.Column(sa.Integer, nullable=False)
    numero_original = sa.Column(sa.String(100), nullable=False)
    equipo_original_id = sa.Column(sa.Integer)
    serie_original = sa.Column(sa.String(100))
    tipo = sa.Column(sa.String(16), nullable=False)
    fecha = sa.Column(sa.Date, nullable=False)
    detalle = sa.Column(sa.Text, nullable=False)
    garantia_hasta = sa.Column(sa.Date)
    creado_en = sa.Column(sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)

    __table_args__ = (
        sa.CheckConstraint("tipo IN ('entrega', 'garantia', 'reclamacion')", name="ck_repair_hist_tipo"),
        sa.CheckConstraint(
            "(tipo = 'garantia' AND garantia_hasta IS NOT NULL AND garantia_hasta >= fecha) "
            "OR (tipo <> 'garantia' AND garantia_hasta IS NULL)",
            name="ck_repair_hist_vigencia",
        ),
        sa.CheckConstraint("fecha >= '2027-01-01'", name="ck_repair_hist_fecha"),
        sa.Index("ix_repair_hist_orden", "company_id", "orden_original_id"),
        sa.Index(
            "uq_repair_hist_entrega_equipo", "company_id", "orden_original_id", "equipo_original_id",
            unique=True,
            postgresql_where=sa.text("tipo = 'entrega' AND equipo_original_id IS NOT NULL"),
            sqlite_where=sa.text("tipo = 'entrega' AND equipo_original_id IS NOT NULL"),
        ),
        sa.Index(
            "uq_repair_hist_entrega_sin_equipo", "company_id", "orden_original_id",
            unique=True,
            postgresql_where=sa.text("tipo = 'entrega' AND equipo_original_id IS NULL"),
            sqlite_where=sa.text("tipo = 'entrega' AND equipo_original_id IS NULL"),
        ),
    )
