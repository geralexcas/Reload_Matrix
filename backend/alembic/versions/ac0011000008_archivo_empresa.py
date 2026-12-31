"""Conservar la identidad tributaria de una empresa archivada."""

from alembic import op
import sqlalchemy as sa

revision = "ac0011000008"
down_revision = "ac0011000007"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("companies", "nit", existing_type=sa.String(20), nullable=True)
    op.create_table(
        "company_archives",
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("nit_original", sa.String(20), nullable=False),
        sa.Column("dv_original", sa.String(1), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("responsable", sa.String(255), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("archivado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("nit_original", "anio", name="uq_company_archive_nit_anio"),
    )


def downgrade():
    conexion = op.get_bind()
    if conexion.execute(sa.text("SELECT 1 FROM company_archives LIMIT 1")).first():
        raise RuntimeError("Hay empresas archivadas. Conserve su identidad y prepare una reversión supervisada.")
    if conexion.execute(sa.text("SELECT 1 FROM companies WHERE nit IS NULL LIMIT 1")).first():
        raise RuntimeError("Hay empresas sin NIT. Revise los datos antes de revertir.")
    op.drop_table("company_archives")
    op.alter_column("companies", "nit", existing_type=sa.String(20), nullable=False)
