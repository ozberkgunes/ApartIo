"""Yönetici–site ataması ve süper yönetici

Mevcut site yöneticileri bugün gördükleri bütün sitelere atanır; süper yönetici ayrıca belirlenir.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-29
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Uygulama açılırken create_all tabloyu açmış, kolonları açmamış olabilir (bkz. 0005)
    has_table, columns = False, set()
    if not context.is_offline_mode():
        inspector = sa.inspect(op.get_bind())
        tables = inspector.get_table_names()
        if "users" not in tables:
            return
        has_table = "site_managers" in tables
        columns = {c["name"] for c in inspector.get_columns("users")}
    for name in ("is_superadmin", "is_owner"):
        if name not in columns:
            op.add_column("users", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))
    if "site_id" not in columns:
        # Kısıtlı kolon: SQLite'ta da çalışan tek yazım
        op.execute("ALTER TABLE users ADD COLUMN site_id INTEGER REFERENCES sites (id)")
    if not has_table:
        op.create_table(
            "site_managers",
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
            sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id"), primary_key=True),
        )
    op.execute(
        "INSERT INTO site_managers (user_id, site_id) SELECT u.id, s.id FROM users u CROSS JOIN sites s "
        "WHERE u.role = 'site_manager' AND NOT EXISTS (SELECT 1 FROM site_managers)"
    )
    # Tek site varsa dairesi olmayan kişiler de o siteye aittir
    op.execute(
        "UPDATE users SET site_id = (SELECT MIN(id) FROM sites) "
        "WHERE site_id IS NULL AND role <> 'site_manager' AND (SELECT COUNT(*) FROM sites) = 1"
    )


def downgrade() -> None:
    op.drop_table("site_managers")
    for name in ("site_id", "is_owner", "is_superadmin"):
        with op.batch_alter_table("users") as batch:
            batch.drop_column(name)
