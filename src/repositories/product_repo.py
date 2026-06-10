"""Product repository."""
from __future__ import annotations
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.product import FgProduct
from ..schemas import Product


def _to_schema(obj: FgProduct) -> Product:
    return Product(
        id=obj.id, name=obj.name, description=obj.description,
        audience_summary=obj.audience_summary, sector=obj.sector,
        created_at=obj.created_at,
    )


async def create_product(db: AsyncSession, product: Product) -> Product:
    obj = FgProduct(
        id=product.id, name=product.name, description=product.description,
        audience_summary=product.audience_summary, sector=product.sector,
        created_at=product.created_at,
    )
    db.add(obj)
    await db.flush()
    return _to_schema(obj)


async def get_product(db: AsyncSession, product_id: str) -> Optional[Product]:
    result = await db.execute(select(FgProduct).where(FgProduct.id == product_id))
    obj = result.scalar_one_or_none()
    return _to_schema(obj) if obj else None


async def list_products(db: AsyncSession) -> list[Product]:
    result = await db.execute(select(FgProduct))
    return [_to_schema(obj) for obj in result.scalars().all()]


async def update_product(db: AsyncSession, product: Product) -> Product:
    result = await db.execute(select(FgProduct).where(FgProduct.id == product.id))
    obj = result.scalar_one_or_none()
    if obj is None:
        raise ValueError(f"Product {product.id} not found")
    obj.name = product.name
    obj.description = product.description
    obj.audience_summary = product.audience_summary
    obj.sector = product.sector
    await db.flush()
    return _to_schema(obj)


async def delete_product(db: AsyncSession, product_id: str) -> bool:
    result = await db.execute(select(FgProduct).where(FgProduct.id == product_id))
    obj = result.scalar_one_or_none()
    if obj is None:
        return False
    await db.delete(obj)
    await db.flush()
    return True
