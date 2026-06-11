"""ORM-модель гипотезы."""
from __future__ import annotations
from typing import Optional

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector

from .base import Base


class FgHypothesis(Base):
    __tablename__ = "fg_hypotheses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    product_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("fg_products.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    variants: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    embedding: Mapped[Optional[list]] = mapped_column(Vector(1024), nullable=True)
