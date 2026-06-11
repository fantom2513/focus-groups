"""ORM-модель сессии фокус-группы."""
from __future__ import annotations
from typing import Optional

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class FgSession(Base):
    __tablename__ = "fg_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    hypothesis_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("fg_hypotheses.id", ondelete="SET NULL"),
        nullable=True,
    )
    persona_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    rounds_config: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    transcript: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summary: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    input_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
