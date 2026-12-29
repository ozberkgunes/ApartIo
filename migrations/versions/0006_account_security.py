"""users.session_version ve login_attempts — oturum iptali, giriş denemesi sınırı

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-29
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Uygulama açılırken create_all tabloyu açmış, kolonu açmamış olabilir (bkz. 0005)
    has_table = has_column = False
    if not context.is_offline_mode():
        inspector = sa.inspect(op.get_bind())
        tables = inspector.get_table_names()
        if "users" not in tables:
            return
        has_table = "login_attempts" in tables
        has_column = any(c["name"] == "session_version" for c in inspector.get_columns("users"))
    if not has_column:
        op.add_column("users", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))
    if not has_table:
        op.create_table(
            "login_attempts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("account", sa.String(64), nullable=False),
            sa.Column("ip", sa.String(64), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_login_attempts_account", "login_attempts", ["account"])
        op.create_index("ix_login_attempts_ip", "login_attempts", ["ip"])


def downgrade() -> None:
    op.drop_table("login_attempts")
    op.drop_column("users", "session_version")
