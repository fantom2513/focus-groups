"""ORM-модель персоны."""
from __future__ import annotations
from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class FgPersona(Base):
    __tablename__ = "fg_personas"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    product_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("fg_products.id", ondelete="CASCADE"),
        nullable=True,
    )
    segment_id: Mapped[str] = mapped_column(String(32), nullable=False)
    segment_label: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    age: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    gender: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    psychotype: Mapped[str] = mapped_column(String(32), nullable=False)
    digital_experience: Mapped[str] = mapped_column(String(32), nullable=False)
    ai_attitude: Mapped[str] = mapped_column(String(32), nullable=False)
    fears: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    decision_triggers: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    background_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_template: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    template_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
