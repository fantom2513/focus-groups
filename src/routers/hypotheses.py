"""Роуты гипотез."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from .. import storage
from ..schemas import Hypothesis, HypothesisCreate

router = APIRouter()


@router.get("/hypotheses", response_model=list[Hypothesis])
async def list_hypotheses(
    product_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await storage.list_hypotheses(db, product_id=product_id)


@router.post("/hypotheses", response_model=Hypothesis, status_code=201)
async def create_hypothesis(body: HypothesisCreate, db: AsyncSession = Depends(get_db)):
    if not await storage.get_product(db, body.product_id):
        raise HTTPException(404, "Продукт не найден")
    hypothesis = Hypothesis(
        id=str(uuid4()),
        created_at=datetime.now(timezone.utc),
        **body.model_dump(),
    )
    return await storage.create_hypothesis(db, hypothesis)


@router.get("/hypotheses/{hypothesis_id}", response_model=Hypothesis)
async def get_hypothesis(hypothesis_id: str, db: AsyncSession = Depends(get_db)):
    h = await storage.get_hypothesis(db, hypothesis_id)
    if not h:
        raise HTTPException(404, "Гипотеза не найдена")
    return h


@router.delete("/hypotheses/{hypothesis_id}", status_code=204)
async def delete_hypothesis(hypothesis_id: str, db: AsyncSession = Depends(get_db)):
    if not await storage.delete_hypothesis(db, hypothesis_id):
        raise HTTPException(404, "Гипотеза не найдена")
