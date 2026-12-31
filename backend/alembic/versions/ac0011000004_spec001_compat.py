"""Importes exactos de notas y columna de ensamblaje del modelo existente."""

import sqlalchemy as sa
from alembic import op

revision = "ac0011000004"
down_revision = "ac0011000003"


def upgrade():
    columns = sa.inspect(op.get_bind()).get_columns("invoice_items")
    if "assembly_group_id" not in {column["name"] for column in columns}:
        op.add_column("invoice_items", sa.Column("assembly_group_id", sa.String(50)))
    op.alter_column(
        "credit_debit_notes",
        "amount",
        type_=sa.Numeric(15, 2),
        existing_type=sa.Float(),
    )


def downgrade():
    # La columna de ensamblaje puede haber existido antes de esta revisión.
    op.alter_column(
        "credit_debit_notes",
        "amount",
        type_=sa.Float(),
        existing_type=sa.Numeric(15, 2),
    )
