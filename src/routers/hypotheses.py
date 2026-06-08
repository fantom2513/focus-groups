"""Роуты гипотез."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from .. import storage
from ..schemas import Hypothesis, HypothesisCreate

router = APIRouter()


@router.get("/hypotheses", response_model=list[Hypothesis])
def list_hypotheses(product_id: Optional[str] = Query(default=None)):
    return storage.list_hypotheses(product_id=product_id)


@router.post("/hypotheses", response_model=Hypothesis, status_code=201)
def create_hypothesis(body: HypothesisCreate):
    if not storage.get_product(body.product_id):
        raise HTTPException(404, "Продукт не найден")
    hypothesis = Hypothesis(**body.model_dump())
    return storage.create_hypothesis(hypothesis)


@router.get("/hypotheses/{hypothesis_id}", response_model=Hypothesis)
def get_hypothesis(hypothesis_id: str):
    h = storage.get_hypothesis(hypothesis_id)
    if not h:
        raise HTTPException(404, "Гипотеза не найдена")
    return h


@router.delete("/hypotheses/{hypothesis_id}", status_code=204)
def delete_hypothesis(hypothesis_id: str):
    if not storage.delete_hypothesis(hypothesis_id):
        raise HTTPException(404, "Гипотеза не найдена")
