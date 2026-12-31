"""Efectos por documento y saldo de venta. No inferir vínculos históricos."""

from alembic import op
import sqlalchemy as sa

revision = "ac0011000003"
down_revision = "ac0011000002"
documents = ("invoices", "purchases", "credit_debit_notes")
amounts = ("balance_due", "amount_received", "change_due")


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE invoice_status ADD VALUE IF NOT EXISTS 'PARTIAL'")
    for table in documents:
        op.add_column(table, sa.Column("ledger", sa.JSON()))
    for field in amounts:
        op.add_column("invoices", sa.Column(field, sa.Numeric(15, 2)))
    op.add_column("purchase_items", sa.Column("allocation", sa.String(30)))
    op.add_column("repair_items", sa.Column("item_type", sa.String(24)))
    for field in ("actual_cost", "consumed_quantity"):
        op.add_column("repair_items", sa.Column(field, sa.Numeric(15, 2)))


def downgrade():
    # PostgreSQL conserva la etiqueta de enum. No degradar si existen abonos parciales.
    for table in documents:
        if (
            op.get_bind()
            .execute(sa.text(f"SELECT 1 FROM {table} WHERE ledger IS NOT NULL LIMIT 1"))
            .first()
        ):
            raise RuntimeError("Existen movimientos de fase 2. Conservar sus vínculos.")
    for table in documents:
        op.drop_column(table, "ledger")
    for field in amounts:
        op.drop_column("invoices", field)
    op.drop_column("purchase_items", "allocation")
    for field in ("item_type", "actual_cost", "consumed_quantity"):
        op.drop_column("repair_items", field)
