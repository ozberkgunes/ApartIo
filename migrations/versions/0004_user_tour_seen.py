"""users.tour_seen_at — tanıtım turu bir kez gösterilsin

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # create_all ile açılmış taze kurulumlarda kolon zaten var — atla (bkz. 0001–0003).
    if not context.is_offline_mode():
        inspector = sa.inspect(op.get_bind())
        if "users" not in inspector.get_table_names():
            return
        if any(col["name"] == "tour_seen_at" for col in inspector.get_columns("users")):
            return
    op.add_column("users", sa.Column("tour_seen_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "tour_seen_at")
