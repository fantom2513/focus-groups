"""Persona repository."""
from __future__ import annotations
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.persona import FgPersona
from ..schemas import Persona


def _to_schema(obj: FgPersona) -> Persona:
    return Persona(
        id=obj.id, product_id=obj.product_id,
        segment_id=obj.segment_id, segment_label=obj.segment_label,
        name=obj.name, age=obj.age, gender=obj.gender, role=obj.role,
        psychotype=obj.psychotype, digital_experience=obj.digital_experience,
        ai_attitude=obj.ai_attitude,
        fears=obj.fears or [], decision_triggers=obj.decision_triggers or [],
        background_notes=obj.background_notes,
    )


async def create_persona(
    db: AsyncSession,
    persona: Persona,
    *,
    is_template: bool = False,
    template_key: Optional[str] = None,
) -> Persona:
    obj = FgPersona(
        id=persona.id, product_id=persona.product_id,
        segment_id=persona.segment_id, segment_label=persona.segment_label,
        name=persona.name, age=persona.age, gender=persona.gender, role=persona.role,
        psychotype=persona.psychotype.value if hasattr(persona.psychotype, "value") else persona.psychotype,
        digital_experience=persona.digital_experience.value if hasattr(persona.digital_experience, "value") else persona.digital_experience,
        ai_attitude=persona.ai_attitude.value if hasattr(persona.ai_attitude, "value") else persona.ai_attitude,
        fears=persona.fears, decision_triggers=persona.decision_triggers,
        background_notes=persona.background_notes,
        is_template=is_template, template_key=template_key,
    )
    db.add(obj)
    await db.flush()
    return _to_schema(obj)


async def get_persona(db: AsyncSession, persona_id: str) -> Optional[Persona]:
    result = await db.execute(select(FgPersona).where(FgPersona.id == persona_id))
    obj = result.scalar_one_or_none()
    return _to_schema(obj) if obj else None


async def list_personas(
    db: AsyncSession,
    product_id: Optional[str] = None,
    is_template: Optional[bool] = None,
) -> list[Persona]:
    stmt = select(FgPersona)
    if product_id is not None:
        stmt = stmt.where(FgPersona.product_id == product_id)
    if is_template is not None:
        stmt = stmt.where(FgPersona.is_template == is_template)
    result = await db.execute(stmt)
    return [_to_schema(obj) for obj in result.scalars().all()]


async def delete_persona(db: AsyncSession, persona_id: str) -> bool:
    result = await db.execute(select(FgPersona).where(FgPersona.id == persona_id))
    obj = result.scalar_one_or_none()
    if obj is None:
        return False
    await db.delete(obj)
    await db.flush()
    return True
