"""Роуты продуктов."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from .. import storage
from ..schemas import Product, ProductCreate

router = APIRouter()


@router.get("/products", response_model=list[Product])
async def list_products(db: AsyncSession = Depends(get_db)):
    return await storage.list_products(db)


@router.post("/products", response_model=Product, status_code=201)
async def create_product(body: ProductCreate, db: AsyncSession = Depends(get_db)):
    product = Product(
        id=str(uuid4()),
        created_at=datetime.now(timezone.utc),
        **body.model_dump(),
    )
    return await storage.create_product(db, product)


@router.get("/products/{product_id}", response_model=Product)
async def get_product(product_id: str, db: AsyncSession = Depends(get_db)):
    p = await storage.get_product(db, product_id)
    if not p:
        raise HTTPException(404, "Продукт не найден")
    return p


@router.patch("/products/{product_id}", response_model=Product)
async def update_product(
    product_id: str, body: ProductCreate, db: AsyncSession = Depends(get_db)
):
    p = await storage.get_product(db, product_id)
    if not p:
        raise HTTPException(404, "Продукт не найден")
    p.name = body.name
    p.description = body.description
    p.audience_summary = body.audience_summary
    p.sector = body.sector
    return await storage.update_product(db, p)


@router.delete("/products/{product_id}", status_code=204)
async def delete_product(product_id: str, db: AsyncSession = Depends(get_db)):
    if not await storage.delete_product(db, product_id):
        raise HTTPException(404, "Продукт не найден")
