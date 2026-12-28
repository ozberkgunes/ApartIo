"""users — e-posta/parola isteğe bağlı, davet bağlantısı alanları

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-29
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # create_all ile açılmış taze kurulumlarda kolonlar zaten var — atla (bkz. 0001, 0002).
    if not context.is_offline_mode():
        inspector = sa.inspect(op.get_bind())
        if "users" not in inspector.get_table_names():
            return
        if any(col["name"] == "invite_token_hash" for col in inspector.get_columns("users")):
            return
    # batch: PostgreSQL'de düz ALTER üretir, SQLite'ta (yerel demo) tabloyu yeniden yazar.
    with op.batch_alter_table("users") as batch:
        batch.alter_column("email", existing_type=sa.String(255), nullable=True)
        batch.alter_column("password_hash", existing_type=sa.String(128), nullable=True)
        batch.add_column(sa.Column("invite_token_hash", sa.String(64), nullable=True))
        batch.add_column(sa.Column("invite_expires_at", sa.DateTime(), nullable=True))
        batch.create_unique_constraint("users_invite_token_hash_key", ["invite_token_hash"])


def downgrade() -> None:
    # E-postası/parolası olmayan kişi varsa NOT NULL geri konamaz; önce o kayıtlar tamamlanmalı.
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("users_invite_token_hash_key", type_="unique")
        batch.drop_column("invite_expires_at")
        batch.drop_column("invite_token_hash")
        batch.alter_column("password_hash", existing_type=sa.String(128), nullable=False)
        batch.alter_column("email", existing_type=sa.String(255), nullable=False)
