"""Storage facade: async delegates to repositories.

Все функции принимают db: AsyncSession первым аргументом.
Роутеры получают db через Depends(get_db), session_service — через BackgroundSessionLocal.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from .schemas import Product, Persona, Hypothesis, Session, SessionStatus
from .repositories import product_repo, persona_repo, hypothesis_repo, session_repo


# ─── Products ───────────────────────────────────────────────────────────────

async def create_product(db: AsyncSession, product: Product) -> Product:
    return await product_repo.create_product(db, product)

async def get_product(db: AsyncSession, product_id: str) -> Optional[Product]:
    return await product_repo.get_product(db, product_id)

async def list_products(db: AsyncSession) -> list[Product]:
    return await product_repo.list_products(db)

async def update_product(db: AsyncSession, product: Product) -> Product:
    return await product_repo.update_product(db, product)

async def delete_product(db: AsyncSession, product_id: str) -> bool:
    return await product_repo.delete_product(db, product_id)


# ─── Personas ───────────────────────────────────────────────────────────────

async def create_persona(db: AsyncSession, persona: Persona, *, is_template: bool = False, template_key: Optional[str] = None) -> Persona:
    return await persona_repo.create_persona(db, persona, is_template=is_template, template_key=template_key)

async def get_persona(db: AsyncSession, persona_id: str) -> Optional[Persona]:
    return await persona_repo.get_persona(db, persona_id)

async def list_personas(db: AsyncSession, product_id: Optional[str] = None) -> list[Persona]:
    return await persona_repo.list_personas(db, product_id=product_id)

async def delete_persona(db: AsyncSession, persona_id: str) -> bool:
    return await persona_repo.delete_persona(db, persona_id)

async def list_templates(db: AsyncSession) -> list[Persona]:
    return await persona_repo.list_personas(db, is_template=True)


# ─── Hypotheses ─────────────────────────────────────────────────────────────

async def create_hypothesis(db: AsyncSession, hypothesis: Hypothesis) -> Hypothesis:
    return await hypothesis_repo.create_hypothesis(db, hypothesis)

async def get_hypothesis(db: AsyncSession, hypothesis_id: str) -> Optional[Hypothesis]:
    return await hypothesis_repo.get_hypothesis(db, hypothesis_id)

async def list_hypotheses(db: AsyncSession, product_id: Optional[str] = None) -> list[Hypothesis]:
    return await hypothesis_repo.list_hypotheses(db, product_id=product_id)

async def delete_hypothesis(db: AsyncSession, hypothesis_id: str) -> bool:
    return await hypothesis_repo.delete_hypothesis(db, hypothesis_id)

async def save_hypothesis_embedding(
    db: AsyncSession, hypothesis_id: str, embedding: list[float]
) -> None:
    return await hypothesis_repo.save_hypothesis_embedding(db, hypothesis_id, embedding)

async def find_similar_hypotheses(
    db: AsyncSession,
    embedding: list[float],
    exclude_id: str,
    top_k: int,
) -> list[Hypothesis]:
    return await hypothesis_repo.find_similar_hypotheses(db, embedding, exclude_id, top_k)


# ─── Sessions ───────────────────────────────────────────────────────────────

async def create_session(db: AsyncSession, session: Session) -> Session:
    return await session_repo.create_session(db, session)

async def get_session(db: AsyncSession, session_id: str) -> Optional[Session]:
    return await session_repo.get_session(db, session_id)

async def list_sessions(db: AsyncSession, hypothesis_id: Optional[str] = None) -> list[Session]:
    return await session_repo.list_sessions(db, hypothesis_id=hypothesis_id)

async def update_session(db: AsyncSession, session: Session) -> Session:
    return await session_repo.update_session(db, session)

async def delete_session(db: AsyncSession, session_id: str) -> bool:
    return await session_repo.delete_session(db, session_id)

async def fail_stale_running(db: AsyncSession, error_message: str = "прервано рестартом сервиса") -> int:
    return await session_repo.fail_stale_running(db, error_message)

async def find_completed_session_by_hash(
    db: AsyncSession, input_hash: str, exclude_id: str
) -> Optional[Session]:
    return await session_repo.find_completed_session_by_hash(db, input_hash, exclude_id)
