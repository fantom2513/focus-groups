"""create fg tables

Revision ID: 001
Revises: 
Create Date: 2026-06-10

"""
from __future__ import annotations
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "fg_products",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("audience_summary", sa.Text(), nullable=True),
        sa.Column("sector", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fg_products")),
    )
    op.create_index(op.f("ix_fg_products_id"), "fg_products", ["id"])

    op.create_table(
        "fg_personas",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("product_id", sa.String(36), nullable=True),
        sa.Column("segment_id", sa.String(32), nullable=False),
        sa.Column("segment_label", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("age", sa.Integer(), nullable=True),
        sa.Column("gender", sa.String(32), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("psychotype", sa.String(32), nullable=False),
        sa.Column("digital_experience", sa.String(32), nullable=False),
        sa.Column("ai_attitude", sa.String(32), nullable=False),
        sa.Column("fears", JSONB(), nullable=False),
        sa.Column("decision_triggers", JSONB(), nullable=False),
        sa.Column("background_notes", sa.Text(), nullable=True),
        sa.Column("is_template", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("template_key", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["product_id"], ["fg_products.id"],
            name=op.f("fk_fg_personas_product_id_fg_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fg_personas")),
    )
    op.create_index(op.f("ix_fg_personas_id"), "fg_personas", ["id"])
    op.create_index(op.f("ix_fg_personas_product_id"), "fg_personas", ["product_id"])

    op.create_table(
        "fg_hypotheses",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("product_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("variants", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["product_id"], ["fg_products.id"],
            name=op.f("fk_fg_hypotheses_product_id_fg_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fg_hypotheses")),
    )
    op.create_index(op.f("ix_fg_hypotheses_id"), "fg_hypotheses", ["id"])
    op.create_index(op.f("ix_fg_hypotheses_product_id"), "fg_hypotheses", ["product_id"])

    op.create_table(
        "fg_sessions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("hypothesis_id", sa.String(36), nullable=True),
        sa.Column("persona_ids", JSONB(), nullable=False),
        sa.Column("rounds_config", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("transcript", JSONB(), nullable=False),
        sa.Column("summary", JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("model_used", sa.String(255), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["hypothesis_id"], ["fg_hypotheses.id"],
            name=op.f("fk_fg_sessions_hypothesis_id_fg_hypotheses"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fg_sessions")),
    )
    op.create_index(op.f("ix_fg_sessions_id"), "fg_sessions", ["id"])
    op.create_index(op.f("ix_fg_sessions_hypothesis_id"), "fg_sessions", ["hypothesis_id"])


def downgrade() -> None:
    op.drop_table("fg_sessions")
    op.drop_table("fg_hypotheses")
    op.drop_table("fg_personas")
    op.drop_table("fg_products")
