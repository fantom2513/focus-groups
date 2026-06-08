"""Роуты продуктов."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import storage
from ..schemas import Product, ProductCreate

router = APIRouter()


@router.get("/products", response_model=list[Product])
def list_products():
    return storage.list_products()


@router.post("/products", response_model=Product, status_code=201)
def create_product(body: ProductCreate):
    product = Product(**body.model_dump())
    return storage.create_product(product)


@router.get("/products/{product_id}", response_model=Product)
def get_product(product_id: str):
    p = storage.get_product(product_id)
    if not p:
        raise HTTPException(404, "Продукт не найден")
    return p


@router.patch("/products/{product_id}", response_model=Product)
def update_product(product_id: str, body: ProductCreate):
    p = storage.get_product(product_id)
    if not p:
        raise HTTPException(404, "Продукт не найден")
    p.name = body.name
    p.description = body.description
    p.audience_summary = body.audience_summary
    return storage.create_product(p)


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: str):
    if not storage.delete_product(product_id):
        raise HTTPException(404, "Продукт не найден")
