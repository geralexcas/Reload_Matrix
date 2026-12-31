"""SPEC-001 M02."""

from alembic import op
import sqlalchemy as sa

revision = "ac0011000002"
down_revision = "ac0011000001"
tables = ["accounting_policies", "accounting_revisions", "accounting_closures"]


def upgrade():
    op.create_unique_constraint(
        "uq_period_company_id", "fiscal_periods", ["company_id", "id"]
    )
    op.create_table(
        "accounting_policies",
        sa.Column("concept", sa.String(length=80), nullable=False),
        sa.Column("starts", sa.Date(), nullable=False),
        sa.Column("ends", sa.Date(), nullable=True),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=255), nullable=False),
        sa.Column("approved_by", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.CheckConstraint("ends IS NULL OR starts <= ends"),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "concept", "starts"),
    )
    op.create_table(
        "accounting_revisions",
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id"),
    )
    op.create_table(
        "accounting_closures",
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "closed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("closed_by", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["closed_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "period_id"],
            ["fiscal_periods.company_id", "fiscal_periods.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "period_id"),
    )

    if op.get_bind().dialect.name == "postgresql":
        for table in tables:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            match = "company_id::text = current_setting('app.tenant_id', true)"
            op.execute(
                f"CREATE POLICY tenant_isolation ON {table} USING ({match}) WITH CHECK ({match})"
            )


def downgrade():
    for table in reversed(tables):
        op.drop_table(table)

    op.drop_constraint("uq_period_company_id", "fiscal_periods", type_="unique")
