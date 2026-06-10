"""Роуты персон."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from .. import storage
from ..schemas import Persona, PersonaCreate

router = APIRouter()


@router.get("/personas", response_model=list[Persona])
async def list_personas(
    product_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await storage.list_personas(db, product_id=product_id)


@router.post("/personas", response_model=Persona, status_code=201)
async def create_persona(body: PersonaCreate, db: AsyncSession = Depends(get_db)):
    if not await storage.get_product(db, body.product_id):
        raise HTTPException(404, "Продукт не найден")
    persona = Persona(
        id=str(uuid4()),
        created_at=datetime.now(timezone.utc),
        **body.model_dump(),
    )
    return await storage.create_persona(db, persona)


@router.get("/personas/templates", response_model=list[Persona])
async def get_persona_templates(db: AsyncSession = Depends(get_db)):
    """Шаблоны персон СОГАЗ из БД (is_template=true)."""
    return await storage.list_templates(db)


@router.delete("/personas/{persona_id}", status_code=204)
async def delete_persona(persona_id: str, db: AsyncSession = Depends(get_db)):
    if not await storage.delete_persona(db, persona_id):
        raise HTTPException(404, "Персона не найдена")
