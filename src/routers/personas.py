"""Роуты персон."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from .. import storage
from ..schemas import Persona, PersonaCreate
from ..templates_data import get_all_templates

router = APIRouter()


@router.get("/personas", response_model=list[Persona])
def list_personas(product_id: Optional[str] = Query(default=None)):
    return storage.list_personas(product_id=product_id)


@router.post("/personas", response_model=Persona, status_code=201)
def create_persona(body: PersonaCreate):
    if not storage.get_product(body.product_id):
        raise HTTPException(404, "Продукт не найден")
    persona = Persona(**body.model_dump())
    return storage.create_persona(persona)


@router.get("/personas/templates")
def get_persona_templates():
    """Встроенные шаблоны персон СОГАЗ (без product_id)."""
    return get_all_templates()


@router.delete("/personas/{persona_id}", status_code=204)
def delete_persona(persona_id: str):
    if not storage.delete_persona(persona_id):
        raise HTTPException(404, "Персона не найдена")
