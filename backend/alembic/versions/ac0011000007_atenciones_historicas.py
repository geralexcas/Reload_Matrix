"""Atenciones nuevas de taller con referencia a órdenes de un archivo externo."""

import sqlalchemy as sa
from alembic import op

revision = "ac0011000007"
down_revision = "ac0011000006"

TABLA = "repair_historical_events"


def upgrade():
    op.create_table(
        TABLA,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("orden_original_id", sa.Integer(), nullable=False),
        sa.Column("numero_original", sa.String(100), nullable=False),
        sa.Column("equipo_original_id", sa.Integer()),
        sa.Column("serie_original", sa.String(100)),
        sa.Column("tipo", sa.String(16), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("detalle", sa.Text(), nullable=False),
        sa.Column("garantia_hasta", sa.Date()),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("tipo IN ('entrega', 'garantia', 'reclamacion')", name="ck_repair_hist_tipo"),
        sa.CheckConstraint(
            "(tipo = 'garantia' AND garantia_hasta IS NOT NULL AND garantia_hasta >= fecha) "
            "OR (tipo <> 'garantia' AND garantia_hasta IS NULL)",
            name="ck_repair_hist_vigencia",
        ),
        sa.CheckConstraint("fecha >= '2027-01-01'", name="ck_repair_hist_fecha"),
    )
    op.create_index("ix_repair_hist_orden", TABLA, ["company_id", "orden_original_id"])
    for sufijo, columnas, condicion in (
        ("equipo", ["company_id", "orden_original_id", "equipo_original_id"], "IS NOT NULL"),
        ("sin_equipo", ["company_id", "orden_original_id"], "IS NULL"),
    ):
        filtro = sa.text(f"tipo = 'entrega' AND equipo_original_id {condicion}")
        op.create_index(
            f"uq_repair_hist_entrega_{sufijo}", TABLA, columnas, unique=True,
            postgresql_where=filtro, sqlite_where=filtro,
        )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE repair_historical_events ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE repair_historical_events FORCE ROW LEVEL SECURITY")
        op.execute("""
            CREATE POLICY tenant_isolation ON repair_historical_events
            USING (company_id::text = current_setting('app.tenant_id', true))
            WITH CHECK (company_id::text = current_setting('app.tenant_id', true))
        """)


def downgrade():
    conexion = op.get_bind()
    if conexion.dialect.name == "postgresql":
        conexion.execute(sa.text("SET LOCAL row_security = off"))
    if conexion.execute(sa.text("SELECT 1 FROM repair_historical_events LIMIT 1")).first():
        raise RuntimeError("Existen atenciones históricas. Conserve sus registros.")
    op.drop_table(TABLA)
