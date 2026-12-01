"""roles, session version and password reset tokens

Revision ID: f1a7c3d9e2b4
Revises: e3a7c1b9d4f2
Create Date: 2026-11-30 00:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1a7c3d9e2b4"
down_revision: Union[str, None] = "e3a7c1b9d4f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    columns = _columns("users")
    if "role" not in columns:
        op.add_column(
            "users",
            sa.Column("role", sa.String(length=20), nullable=False, server_default="user"),
        )
    if "reset_token_hash" not in columns:
        op.add_column(
            "users",
            sa.Column("reset_token_hash", sa.String(length=64), nullable=True),
        )
    if "reset_token_expires_at" not in columns:
        op.add_column(
            "users",
            sa.Column("reset_token_expires_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "session_version" not in columns:
        op.add_column(
            "users",
            sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"),
        )

    op.execute("CREATE INDEX IF NOT EXISTS ix_users_role ON users (role)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_users_reset_token_hash "
        "ON users (reset_token_hash)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_users_reset_token_hash")
    op.execute("DROP INDEX IF EXISTS ix_users_role")
    with op.batch_alter_table("users") as batch:
        columns = _columns("users")
        if "session_version" in columns:
            batch.drop_column("session_version")
        if "reset_token_expires_at" in columns:
            batch.drop_column("reset_token_expires_at")
        if "reset_token_hash" in columns:
            batch.drop_column("reset_token_hash")
        if "role" in columns:
            batch.drop_column("role")
