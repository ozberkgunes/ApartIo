"""Talep fotoğrafları

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-29
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Uygulama açılırken create_all tabloyu açmış olabilir (bkz. 0005)
    if not context.is_offline_mode():
        tables = sa.inspect(op.get_bind()).get_table_names()
        if "ticket_photos" in tables or "tickets" not in tables:
            return
    op.create_table(
        "ticket_photos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("tickets.id"), nullable=False),
        sa.Column("stored_name", sa.String(64), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("ticket_photos")
