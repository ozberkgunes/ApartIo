"""unit_types tablosu ve dues_definitions.unit_type — tipe göre aidat

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Taze kurulumda create_all hepsini açmıştır; mevcut kurulumda uygulama açılırken yalnız tablo açılmış
    # olabilir. Bu yüzden tablo ve kolon ayrı ayrı denetlenir (bkz. 0001–0004).
    has_table = has_column = False
    if not context.is_offline_mode():
        inspector = sa.inspect(op.get_bind())
        tables = inspector.get_table_names()
        if "dues_definitions" not in tables:
            return
        has_table = "unit_types" in tables
        has_column = any(c["name"] == "unit_type" for c in inspector.get_columns("dues_definitions"))
    if not has_table:
        op.create_table(
            "unit_types",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id"), nullable=False),
            sa.Column("name", sa.String(24), nullable=False),
            sa.Column("dues_amount", sa.Numeric(12, 2), nullable=True),
            sa.UniqueConstraint("site_id", "name", name="uq_unit_types_site_name"),
        )
    if not has_column:
        op.add_column("dues_definitions", sa.Column("unit_type", sa.String(24), nullable=True))
    # Dairelerde yazılı tipler listeye taşınır
    op.execute(
        "INSERT INTO unit_types (site_id, name) "
        "SELECT DISTINCT b.site_id, a.unit_type FROM apartments a JOIN blocks b ON b.id = a.block_id "
        "WHERE a.unit_type IS NOT NULL AND a.unit_type <> '' AND NOT EXISTS "
        "(SELECT 1 FROM unit_types t WHERE t.site_id = b.site_id AND t.name = a.unit_type)"
    )


def downgrade() -> None:
    op.drop_column("dues_definitions", "unit_type")
    op.drop_table("unit_types")
