"""add pgvector embedding to fg_hypotheses

Revision ID: 003
Revises: 002
Create Date: 2026-06-11

"""
from __future__ import annotations
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE fg_hypotheses ADD COLUMN embedding vector(1024)")
    op.execute(
        "CREATE INDEX ix_fg_hypotheses_embedding ON fg_hypotheses "
        "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_fg_hypotheses_embedding")
    op.execute("ALTER TABLE fg_hypotheses DROP COLUMN IF EXISTS embedding")
