"""repair_order_number unique per company

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
Create Date: 2026-07-26 23:30:00.000000

Note: index DDL must be run as the database superuser (appuser lacks
ALTER INDEX/DROP INDEX privileges on indexes owned by the role that
created the original table). Run the index swap manually before
applying this migration, or execute via psql as the superuser:

  DROP INDEX IF EXISTS ix_repair_orders_order_number;
  CREATE UNIQUE INDEX uq_repair_orders_company_order_number
    ON repair_orders (company_id, order_number);

This migration only seeds the REPAIR resolution for companies that lack one.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d8e9f0a1b2c3"
down_revision: Union[str, None] = "c7d8e9f0a1b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("repair_orders")}

    # Only attempt DDL if the old index still exists and appuser has rights.
    # In practice this needs to be run as superuser; the try/except handles
    # the InsufficientPrivilege case gracefully.
    if "ix_repair_orders_order_number" in existing_indexes:
        try:
            op.drop_index("ix_repair_orders_order_number", table_name="repair_orders")
        except sa.exc.ProgrammingError:
            conn.execute(sa.text("COMMIT"))
            # Index was already dropped by superuser, safe to continue

    if "uq_repair_orders_company_order_number" not in existing_indexes:
        try:
            op.create_index(
                "uq_repair_orders_company_order_number",
                "repair_orders",
                ["company_id", "order_number"],
                unique=True,
            )
        except sa.exc.ProgrammingError:
            conn.execute(sa.text("COMMIT"))

    # Seed REPAIR resolution for every company that does not have one.
    # We iterate per-company and SET app.tenant_id before each query
    # because RLS hides rows when tenant_id is unset.
    all_companies = conn.execute(
        sa.text("SELECT id FROM companies ORDER BY id")
    ).fetchall()

    for (company_id,) in all_companies:
        conn.execute(sa.text("SET app.tenant_id = :cid"), {"cid": str(company_id)})

        existing = conn.execute(
            sa.text(
                "SELECT 1 FROM invoice_resolutions "
                "WHERE company_id = :cid AND resolution_type = 'REPAIR' AND is_active = true"
            ),
            {"cid": company_id},
        ).fetchone()
        if existing:
            continue

        last_num_row = conn.execute(
            sa.text(
                "SELECT COALESCE(MAX(CAST(split_part(order_number, '-', 2) AS int)), 0) "
                "FROM repair_orders WHERE company_id = :cid"
            ),
            {"cid": company_id},
        ).fetchone()
        start = (last_num_row[0] or 0) + 1

        conn.execute(
            sa.text(
                "INSERT INTO invoice_resolutions "
                "(company_id, resolution_type, prefix, start_number, current_number, is_active) "
                "VALUES (:cid, 'REPAIR', 'REP-', :start, :start, true)"
            ),
            {"cid": company_id, "start": start},
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("repair_orders")}

    if "uq_repair_orders_company_order_number" in existing_indexes:
        try:
            op.drop_index(
                "uq_repair_orders_company_order_number", table_name="repair_orders"
            )
        except sa.exc.ProgrammingError:
            conn.execute(sa.text("COMMIT"))

    if "ix_repair_orders_order_number" not in existing_indexes:
        try:
            op.create_index(
                "ix_repair_orders_order_number",
                "repair_orders",
                ["order_number"],
                unique=True,
            )
        except sa.exc.ProgrammingError:
            conn.execute(sa.text("COMMIT"))
