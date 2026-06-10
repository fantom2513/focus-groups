"""
In-memory хранилище. При рестарте сервера данные сбрасываются — это
сознательный выбор для тестового режима сервиса (без PostgreSQL/Alembic).
"""
from __future__ import annotations

from typing import Optional
from .schemas import Product, Persona, Hypothesis, Session, SessionStatus

# Четыре словаря-хранилища
products:    dict[str, Product]    = {}
personas:    dict[str, Persona]    = {}
hypotheses:  dict[str, Hypothesis] = {}
sessions:    dict[str, Session]    = {}


# ─── Products ───────────────────────────────────────────────────────────────

def create_product(product: Product) -> Product:
    products[product.id] = product
    return product

def get_product(product_id: str) -> Optional[Product]:
    return products.get(product_id)

def list_products() -> list[Product]:
    return list(products.values())

def delete_product(product_id: str) -> bool:
    return products.pop(product_id, None) is not None


# ─── Personas ───────────────────────────────────────────────────────────────

def create_persona(persona: Persona) -> Persona:
    personas[persona.id] = persona
    return persona

def get_persona(persona_id: str) -> Optional[Persona]:
    return personas.get(persona_id)

def list_personas(product_id: Optional[str] = None) -> list[Persona]:
    all_p = list(personas.values())
    if product_id:
        all_p = [p for p in all_p if p.product_id == product_id]
    return all_p

def delete_persona(persona_id: str) -> bool:
    return personas.pop(persona_id, None) is not None


# ─── Hypotheses ─────────────────────────────────────────────────────────────

def create_hypothesis(hypothesis: Hypothesis) -> Hypothesis:
    hypotheses[hypothesis.id] = hypothesis
    return hypothesis

def get_hypothesis(hypothesis_id: str) -> Optional[Hypothesis]:
    return hypotheses.get(hypothesis_id)

def list_hypotheses(product_id: Optional[str] = None) -> list[Hypothesis]:
    all_h = list(hypotheses.values())
    if product_id:
        all_h = [h for h in all_h if h.product_id == product_id]
    return all_h

def delete_hypothesis(hypothesis_id: str) -> bool:
    return hypotheses.pop(hypothesis_id, None) is not None


# ─── Sessions ───────────────────────────────────────────────────────────────

def create_session(session: Session) -> Session:
    sessions[session.id] = session
    return session

def get_session(session_id: str) -> Optional[Session]:
    return sessions.get(session_id)

def list_sessions(hypothesis_id: Optional[str] = None) -> list[Session]:
    all_s = list(sessions.values())
    if hypothesis_id:
        all_s = [s for s in all_s if s.hypothesis_id == hypothesis_id]
    return all_s

def update_session(session: Session) -> Session:
    sessions[session.id] = session
    return session

def delete_session(session_id: str) -> bool:
    return sessions.pop(session_id, None) is not None


def fail_stale_running(error_message: str = "прервано рестартом сервиса") -> int:
    """Mark all running sessions as failed. Returns count of affected sessions."""
    count = 0
    for session in sessions.values():
        if session.status == SessionStatus.running:
            session.status = SessionStatus.failed
            session.error = error_message
            count += 1
    return count
