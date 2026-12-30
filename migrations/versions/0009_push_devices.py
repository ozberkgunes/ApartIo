"""Anlık bildirim alan cihazlar

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-30
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Uygulama açılırken create_all tabloyu açmış olabilir (bkz. 0005)
    if not context.is_offline_mode():
        tables = sa.inspect(op.get_bind()).get_table_names()
        if "push_devices" in tables or "users" not in tables:
            return
    op.create_table(
        "push_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("endpoint", sa.String(700), nullable=False, unique=True),
        sa.Column("p256dh", sa.String(100), nullable=False),
        sa.Column("auth", sa.String(40), nullable=False),
        sa.Column("kinds", sa.String(100), nullable=False),
        sa.Column("session_version", sa.Integer(), nullable=False),
    )
    op.create_index("ix_push_devices_user_id", "push_devices", ["user_id"])


def downgrade() -> None:
    op.drop_table("push_devices")
