"""Estado de configuración y capacidades de empresas."""
from alembic import op
import sqlalchemy as sa

revision = "ac0011000009"
down_revision = "ac0011000008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("companies", sa.Column("estado_configuracion", sa.String(20), nullable=False, server_default="heredada"))
    op.add_column("companies", sa.Column("capacidades", sa.JSON(), nullable=True))
    op.add_column("companies", sa.Column("responsable_iva", sa.Boolean(), nullable=True))
    op.add_column("companies", sa.Column("version_configuracion", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("companies", sa.Column("revision_solicitada", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("companies", sa.Column("configuracion_completada_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("companies", sa.Column("configuracion_completada_por", sa.Integer(), nullable=True))
    op.add_column("companies", sa.Column("ultima_finalizacion_base", sa.Integer(), nullable=True))
    op.create_check_constraint("ck_company_estado_configuracion", "companies",
                               "estado_configuracion IN ('pendiente', 'completada', 'heredada')")
    op.alter_column("companies", "estado_configuracion", server_default="pendiente")


def downgrade():
    conexion = op.get_bind()
    if conexion.execute(sa.text("SELECT 1 FROM companies WHERE estado_configuracion <> 'heredada' OR capacidades IS NOT NULL OR responsable_iva IS NOT NULL OR version_configuracion <> 1 OR revision_solicitada OR configuracion_completada_en IS NOT NULL OR configuracion_completada_por IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Hay configuraciones nuevas. Respalde y revise los datos antes de revertir.")
    op.drop_constraint("ck_company_estado_configuracion", "companies", type_="check")
    for columna in ("ultima_finalizacion_base", "configuracion_completada_por", "configuracion_completada_en",
                    "revision_solicitada", "version_configuracion", "responsable_iva", "capacidades", "estado_configuracion"):
        op.drop_column("companies", columna)
