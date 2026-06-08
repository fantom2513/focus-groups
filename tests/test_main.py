"""Smoke-тесты приложения: health, монтирование роутов, базовый CRUD-флоу."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src import storage
from src.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clear_storage():
    storage.products.clear()
    storage.personas.clear()
    storage.hypotheses.clear()
    storage.sessions.clear()
    yield
    storage.products.clear()
    storage.personas.clear()
    storage.hypotheses.clear()
    storage.sessions.clear()


def test_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "service": "focus-groups"}


def test_product_crud_flow_under_prefix():
    resp = client.post("/api/focus-groups/products", json={"name": "P", "description": "d"})
    assert resp.status_code == 201
    product_id = resp.json()["id"]

    resp = client.get(f"/api/focus-groups/products/{product_id}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "P"

    resp = client.get("/api/focus-groups/products")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_persona_templates_endpoint():
    resp = client.get("/api/focus-groups/personas/templates")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    assert len(resp.json()) > 0


def test_create_persona_requires_existing_product():
    resp = client.post("/api/focus-groups/personas", json={
        "product_id": "nope", "segment_id": "S1", "segment_label": "Сегмент",
        "name": "Аня", "role": "ЛПР", "psychotype": "skeptic",
        "digital_experience": "medium", "ai_attitude": "pragmatist",
    })
    assert resp.status_code == 404


def test_create_session_requires_existing_hypothesis():
    resp = client.post("/api/focus-groups/sessions", json={
        "hypothesis_id": "nope", "persona_ids": [], "rounds": 1,
    })
    assert resp.status_code == 404
