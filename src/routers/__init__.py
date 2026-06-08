"""Роутеры Focus Groups API."""
from .products import router as products_router
from .personas import router as personas_router
from .hypotheses import router as hypotheses_router
from .sessions import router as sessions_router

__all__ = [
    "products_router",
    "personas_router",
    "hypotheses_router",
    "sessions_router",
]
