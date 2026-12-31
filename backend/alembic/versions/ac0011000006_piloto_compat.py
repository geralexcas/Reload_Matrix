"""Compatibilidad de billeteras y repuestos detectada en el piloto T38."""

import sqlalchemy as sa
from alembic import op

revision = "ac0011000006"
down_revision = "ac0011000005"


def upgrade():
    conexion = op.get_bind()
    esquema = sa.inspect(conexion)
    if "loyalty_points" not in {columna["name"] for columna in esquema.get_columns("wallets")}:
        op.add_column(
            "wallets",
            sa.Column("loyalty_points", sa.Numeric(15, 2), server_default=sa.text("0")),
        )
    if "warranty_days" not in {columna["name"] for columna in esquema.get_columns("repair_items")}:
        op.add_column("repair_items", sa.Column("warranty_days", sa.Integer()))
    if conexion.dialect.name == "postgresql":
        op.execute("ALTER TYPE wallet_tx_types ADD VALUE IF NOT EXISTS 'LOYALTY_EARN'")
        op.execute("ALTER TYPE wallet_tx_types ADD VALUE IF NOT EXISTS 'LOYALTY_REDEEM'")


def downgrade():
    # Algunas instalaciones ya tenían estos campos. Conservar puntos,
    # movimientos y días de garantía evita eliminar información registrada.
    pass
