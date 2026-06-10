"""Repository tests (требуют postgres-focus-groups контейнер)."""
from __future__ import annotations

import uuid
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.repositories import product_repo, persona_repo, hypothesis_repo, session_repo
from src.schemas import (
    Product, ProductCreate,
    Persona, PersonaCreate, Psychotype, DigitalExperience, AiAttitude,
    Hypothesis, HypothesisCreate, HypothesisType, HypothesisVariant,
    Session, SessionCreate, SessionStatus,
)

pytestmark = pytest.mark.asyncio


# ──────────────────────────── helpers ────────────────────────────────────────

def make_product(**kwargs) -> Product:
    return Product(id=str(uuid.uuid4()), name="Test Product", description="desc", **kwargs)

def make_persona(product_id: str, is_template: bool = False, template_key: str | None = None, **kwargs) -> tuple[Persona, dict]:
    """Returns (Persona, repo_kwargs) — repo_kwargs passed to create_persona."""
    persona = Persona(
        id=str(uuid.uuid4()), product_id=product_id,
        segment_id="S1", segment_label="Label", name="Анна",
        role="Описание роли", psychotype=Psychotype.pragmatist,
        digital_experience=DigitalExperience.high, ai_attitude=AiAttitude.pragmatist,
        **kwargs
    )
    return persona, {"is_template": is_template, "template_key": template_key}

def make_hypothesis(product_id: str, **kwargs) -> Hypothesis:
    return Hypothesis(
        id=str(uuid.uuid4()), product_id=product_id,
        title="Гипотеза A/B", type=HypothesisType.utm_copy,
        variants={"A": HypothesisVariant(label="A", content="Вариант А"),
                  "B": HypothesisVariant(label="B", content="Вариант Б")},
        **kwargs
    )

def make_session(hypothesis_id: str, persona_ids: list[str]) -> Session:
    return Session(
        id=str(uuid.uuid4()), hypothesis_id=hypothesis_id,
        persona_ids=persona_ids, rounds_config=3,
    )


# ──────────────────────────── product_repo ───────────────────────────────────

async def test_create_and_get_product(db: AsyncSession):
    product = make_product()
    created = await product_repo.create_product(db, product)
    assert created.id == product.id

    fetched = await product_repo.get_product(db, product.id)
    assert fetched is not None
    assert fetched.id == product.id
    assert fetched.name == "Test Product"


async def test_list_products(db: AsyncSession):
    p1 = await product_repo.create_product(db, make_product())
    p2 = await product_repo.create_product(db, make_product())
    items = await product_repo.list_products(db)
    ids = [x.id for x in items]
    assert p1.id in ids
    assert p2.id in ids


async def test_delete_product(db: AsyncSession):
    p = await product_repo.create_product(db, make_product())
    deleted = await product_repo.delete_product(db, p.id)
    assert deleted is True
    assert await product_repo.get_product(db, p.id) is None


async def test_delete_product_not_found(db: AsyncSession):
    result = await product_repo.delete_product(db, str(uuid.uuid4()))
    assert result is False


# ──────────────────────────── persona_repo ───────────────────────────────────

async def test_create_and_get_persona(db: AsyncSession):
    product = await product_repo.create_product(db, make_product())
    persona, kw = make_persona(product_id=product.id)
    created = await persona_repo.create_persona(db, persona, **kw)
    assert created.id == persona.id

    fetched = await persona_repo.get_persona(db, persona.id)
    assert fetched is not None
    assert fetched.name == "Анна"


async def test_list_personas_by_product(db: AsyncSession):
    p1 = await product_repo.create_product(db, make_product())
    p2 = await product_repo.create_product(db, make_product())
    p1_persona, kw1 = make_persona(product_id=p1.id)
    pe1 = await persona_repo.create_persona(db, p1_persona, **kw1)
    p2_persona, kw2 = make_persona(product_id=p2.id)
    await persona_repo.create_persona(db, p2_persona, **kw2)

    items = await persona_repo.list_personas(db, product_id=p1.id)
    assert len(items) == 1
    assert items[0].id == pe1.id


async def test_list_templates(db: AsyncSession):
    product = await product_repo.create_product(db, make_product())
    t_persona, t_kw = make_persona(product_id=product.id, is_template=True, template_key="t1")
    t = await persona_repo.create_persona(db, t_persona, **t_kw)
    n_persona, n_kw = make_persona(product_id=product.id)
    n = await persona_repo.create_persona(db, n_persona, **n_kw)

    templates = await persona_repo.list_personas(db, is_template=True)
    assert any(x.id == t.id for x in templates)
    assert not any(x.id == n.id for x in templates)


# ──────────────────────────── hypothesis_repo ────────────────────────────────

async def test_create_and_get_hypothesis(db: AsyncSession):
    product = await product_repo.create_product(db, make_product())
    h = make_hypothesis(product_id=product.id)
    created = await hypothesis_repo.create_hypothesis(db, h)
    assert created.id == h.id

    fetched = await hypothesis_repo.get_hypothesis(db, h.id)
    assert fetched is not None
    assert fetched.title == "Гипотеза A/B"


async def test_list_hypotheses_by_product(db: AsyncSession):
    product = await product_repo.create_product(db, make_product())
    h = await hypothesis_repo.create_hypothesis(db, make_hypothesis(product_id=product.id))
    items = await hypothesis_repo.list_hypotheses(db, product_id=product.id)
    assert any(x.id == h.id for x in items)


# ──────────────────────────── session_repo ───────────────────────────────────

async def test_create_and_get_session(db: AsyncSession):
    product = await product_repo.create_product(db, make_product())
    h = await hypothesis_repo.create_hypothesis(db, make_hypothesis(product_id=product.id))
    pe_obj, pe_kw = make_persona(product_id=product.id)
    pe = await persona_repo.create_persona(db, pe_obj, **pe_kw)
    s = make_session(hypothesis_id=h.id, persona_ids=[pe.id])
    created = await session_repo.create_session(db, s)
    assert created.id == s.id
    assert created.status == SessionStatus.pending


async def test_update_session_status(db: AsyncSession):
    product = await product_repo.create_product(db, make_product())
    h = await hypothesis_repo.create_hypothesis(db, make_hypothesis(product_id=product.id))
    pe_obj, pe_kw = make_persona(product_id=product.id)
    pe = await persona_repo.create_persona(db, pe_obj, **pe_kw)
    s = await session_repo.create_session(db, make_session(hypothesis_id=h.id, persona_ids=[pe.id]))

    s.status = SessionStatus.running
    updated = await session_repo.update_session(db, s)
    assert updated.status == SessionStatus.running


async def test_fail_stale_running(db: AsyncSession):
    product = await product_repo.create_product(db, make_product())
    h = await hypothesis_repo.create_hypothesis(db, make_hypothesis(product_id=product.id))
    pe_obj, pe_kw = make_persona(product_id=product.id)
    pe = await persona_repo.create_persona(db, pe_obj, **pe_kw)
    s = await session_repo.create_session(db, make_session(hypothesis_id=h.id, persona_ids=[pe.id]))

    # Вручную выставляем running
    s.status = SessionStatus.running
    await session_repo.update_session(db, s)

    count = await session_repo.fail_stale_running(db)
    assert count >= 1

    fetched = await session_repo.get_session(db, s.id)
    assert fetched.status == SessionStatus.failed
