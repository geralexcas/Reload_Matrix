"""SPEC-001 M01."""

from alembic import op
import sqlalchemy as sa

revision = "ac0011000001"
down_revision = "d8e9f0a1b2c3"
tables = [
    "accounting_events",
    "accounting_event_lines",
    "accounting_applications",
    "accounting_dispatches",
]


def upgrade():
    op.create_unique_constraint(
        "uq_chart_company_id", "chart_of_accounts", ["company_id", "id"]
    )
    op.create_table(
        "accounting_events",
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("request_key", sa.String(length=120), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=60), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("reversed_event_id", sa.Integer(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "reversed_event_id"],
            ["accounting_events.company_id", "accounting_events.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "id"),
        sa.UniqueConstraint("company_id", "kind", "request_key"),
    )
    op.create_table(
        "accounting_event_lines",
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("source_line", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("reversed_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "amount > 0 AND reversed_amount >= 0 AND reversed_amount <= amount"
        ),
        sa.CheckConstraint("unit_cost IS NULL OR unit_cost >= 0"),
        sa.ForeignKeyConstraint(
            ["company_id", "event_id"],
            ["accounting_events.company_id", "accounting_events.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "event_id", "source_line"),
        sa.UniqueConstraint("company_id", "id"),
    )
    op.create_table(
        "accounting_applications",
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("line_id", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.CheckConstraint("amount > 0"),
        sa.ForeignKeyConstraint(
            ["company_id", "account_id"],
            ["chart_of_accounts.company_id", "chart_of_accounts.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "event_id"],
            ["accounting_events.company_id", "accounting_events.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id", "line_id"],
            ["accounting_event_lines.company_id", "accounting_event_lines.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id", "event_id", "line_id", "method", "account_id"
        ),
    )
    op.create_table(
        "accounting_dispatches",
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("destination", sa.String(length=60), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("sent", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id", "event_id"],
            ["accounting_events.company_id", "accounting_events.id"],
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "event_id", "destination"),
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

    op.drop_constraint("uq_chart_company_id", "chart_of_accounts", type_="unique")
