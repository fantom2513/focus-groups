"""Hypothesis repository."""
from __future__ import annotations
from typing import Optional

from sqlalchemy import select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.hypothesis import FgHypothesis
from ..schemas import Hypothesis, HypothesisVariant


def _variants_to_dict(variants: dict) -> dict:
    """Pydantic HypothesisVariant objects → plain dicts для JSONB."""
    result = {}
    for k, v in variants.items():
        if isinstance(v, HypothesisVariant):
            result[k] = {"label": v.label, "content": v.content}
        else:
            result[k] = v
    return result


def _to_schema(obj: FgHypothesis) -> Hypothesis:
    variants_parsed = {
        k: HypothesisVariant(**v) if isinstance(v, dict) else v
        for k, v in (obj.variants or {}).items()
    }
    return Hypothesis(
        id=obj.id, product_id=obj.product_id, title=obj.title,
        type=obj.type, context=obj.context,
        variants=variants_parsed, created_at=obj.created_at,
    )


async def create_hypothesis(db: AsyncSession, hypothesis: Hypothesis) -> Hypothesis:
    obj = FgHypothesis(
        id=hypothesis.id, product_id=hypothesis.product_id,
        title=hypothesis.title,
        type=hypothesis.type.value if hasattr(hypothesis.type, "value") else hypothesis.type,
        context=hypothesis.context,
        variants=_variants_to_dict(hypothesis.variants),
        created_at=hypothesis.created_at,
    )
    db.add(obj)
    await db.flush()
    return _to_schema(obj)


async def get_hypothesis(db: AsyncSession, hypothesis_id: str) -> Optional[Hypothesis]:
    result = await db.execute(select(FgHypothesis).where(FgHypothesis.id == hypothesis_id))
    obj = result.scalar_one_or_none()
    return _to_schema(obj) if obj else None


async def list_hypotheses(
    db: AsyncSession, product_id: Optional[str] = None
) -> list[Hypothesis]:
    stmt = select(FgHypothesis)
    if product_id is not None:
        stmt = stmt.where(FgHypothesis.product_id == product_id)
    result = await db.execute(stmt)
    return [_to_schema(obj) for obj in result.scalars().all()]


async def delete_hypothesis(db: AsyncSession, hypothesis_id: str) -> bool:
    result = await db.execute(select(FgHypothesis).where(FgHypothesis.id == hypothesis_id))
    obj = result.scalar_one_or_none()
    if obj is None:
        return False
    await db.delete(obj)
    await db.flush()
    return True


async def save_hypothesis_embedding(
    db: AsyncSession, hypothesis_id: str, embedding: list[float]
) -> None:
    await db.execute(
        sa_update(FgHypothesis)
        .where(FgHypothesis.id == hypothesis_id)
        .values(embedding=embedding)
    )
    await db.flush()


async def find_similar_hypotheses(
    db: AsyncSession,
    embedding: list[float],
    exclude_id: str,
    top_k: int,
) -> list[Hypothesis]:
    result = await db.execute(
        select(FgHypothesis)
        .where(FgHypothesis.embedding.is_not(None))
        .where(FgHypothesis.id != exclude_id)
        .order_by(FgHypothesis.embedding.cosine_distance(embedding))
        .limit(top_k)
    )
    return [_to_schema(obj) for obj in result.scalars().all()]
