"""add input_hash to fg_sessions

Revision ID: 002
Revises: 001
Create Date: 2026-06-11

"""
from __future__ import annotations
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("fg_sessions", sa.Column("input_hash", sa.String(64), nullable=True))
    op.create_index(
        "ix_fg_sessions_input_hash",
        "fg_sessions",
        ["input_hash"],
        postgresql_where=sa.text("status = 'completed'"),
    )


def downgrade() -> None:
    op.drop_index("ix_fg_sessions_input_hash", table_name="fg_sessions")
    op.drop_column("fg_sessions", "input_hash")
