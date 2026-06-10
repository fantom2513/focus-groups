"""Реэкспорт всех ORM-моделей (нужно для Alembic Base.metadata)."""
from .base import Base
from .product import FgProduct
from .persona import FgPersona
from .hypothesis import FgHypothesis
from .session import FgSession

__all__ = ["Base", "FgProduct", "FgPersona", "FgHypothesis", "FgSession"]
