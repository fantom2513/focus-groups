"""
FastAPI-приложение. Все роуты под /api/focus-groups. Аутентификации нет.
Запуск: uvicorn main:app --reload --port 8008
"""
from __future__ import annotations

import asyncio
import json as json_module
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse

import storage
from schemas import (
    Product, ProductCreate,
    Persona, PersonaCreate,
    Hypothesis, HypothesisCreate,
    Session, SessionCreate,
)
from templates_data import get_all_templates, make_persona_create
import session_service

app = FastAPI(title="Focus Groups API", version="0.1.0")

PREFIX = "/api/focus-groups"


# ═══════════════════════════════════════════════════════════════════════════
# Products
# ═══════════════════════════════════════════════════════════════════════════

@app.get(f"{PREFIX}/products", response_model=list[Product])
def list_products():
    return storage.list_products()


@app.post(f"{PREFIX}/products", response_model=Product, status_code=201)
def create_product(body: ProductCreate):
    product = Product(**body.model_dump())
    return storage.create_product(product)


@app.get(f"{PREFIX}/products/{{product_id}}", response_model=Product)
def get_product(product_id: str):
    p = storage.get_product(product_id)
    if not p:
        raise HTTPException(404, "Продукт не найден")
    return p


@app.patch(f"{PREFIX}/products/{{product_id}}", response_model=Product)
def update_product(product_id: str, body: ProductCreate):
    p = storage.get_product(product_id)
    if not p:
        raise HTTPException(404, "Продукт не найден")
    p.name = body.name
    p.description = body.description
    p.audience_summary = body.audience_summary
    return storage.create_product(p)


@app.delete(f"{PREFIX}/products/{{product_id}}", status_code=204)
def delete_product(product_id: str):
    if not storage.delete_product(product_id):
        raise HTTPException(404, "Продукт не найден")


# ═══════════════════════════════════════════════════════════════════════════
# Personas
# ═══════════════════════════════════════════════════════════════════════════

@app.get(f"{PREFIX}/personas", response_model=list[Persona])
def list_personas(product_id: Optional[str] = Query(default=None)):
    return storage.list_personas(product_id=product_id)


@app.post(f"{PREFIX}/personas", response_model=Persona, status_code=201)
def create_persona(body: PersonaCreate):
    if not storage.get_product(body.product_id):
        raise HTTPException(404, "Продукт не найден")
    persona = Persona(**body.model_dump())
    return storage.create_persona(persona)


@app.get(f"{PREFIX}/personas/templates")
def get_persona_templates():
    """Встроенные шаблоны персон СОГАЗ (без product_id)."""
    return get_all_templates()


@app.delete(f"{PREFIX}/personas/{{persona_id}}", status_code=204)
def delete_persona(persona_id: str):
    if not storage.delete_persona(persona_id):
        raise HTTPException(404, "Персона не найдена")


# ═══════════════════════════════════════════════════════════════════════════
# Hypotheses
# ═══════════════════════════════════════════════════════════════════════════

@app.get(f"{PREFIX}/hypotheses", response_model=list[Hypothesis])
def list_hypotheses(product_id: Optional[str] = Query(default=None)):
    return storage.list_hypotheses(product_id=product_id)


@app.post(f"{PREFIX}/hypotheses", response_model=Hypothesis, status_code=201)
def create_hypothesis(body: HypothesisCreate):
    if not storage.get_product(body.product_id):
        raise HTTPException(404, "Продукт не найден")
    hypothesis = Hypothesis(**body.model_dump())
    return storage.create_hypothesis(hypothesis)


@app.get(f"{PREFIX}/hypotheses/{{hypothesis_id}}", response_model=Hypothesis)
def get_hypothesis(hypothesis_id: str):
    h = storage.get_hypothesis(hypothesis_id)
    if not h:
        raise HTTPException(404, "Гипотеза не найдена")
    return h


@app.delete(f"{PREFIX}/hypotheses/{{hypothesis_id}}", status_code=204)
def delete_hypothesis(hypothesis_id: str):
    if not storage.delete_hypothesis(hypothesis_id):
        raise HTTPException(404, "Гипотеза не найдена")


# ═══════════════════════════════════════════════════════════════════════════
# Sessions
# ═══════════════════════════════════════════════════════════════════════════

@app.post(f"{PREFIX}/sessions", response_model=Session, status_code=201)
async def create_session(body: SessionCreate):
    if not storage.get_hypothesis(body.hypothesis_id):
        raise HTTPException(404, "Гипотеза не найдена")
    for pid in body.persona_ids:
        if not storage.get_persona(pid):
            raise HTTPException(404, f"Персона {pid} не найдена")

    session = Session(
        hypothesis_id=body.hypothesis_id,
        persona_ids=body.persona_ids,
        rounds_config=body.rounds,
    )
    storage.create_session(session)

    # Запуск фоновой задачи — не блокирует ответ
    asyncio.create_task(session_service.run_session(session.id))

    return session


@app.get(f"{PREFIX}/sessions", response_model=list[Session])
def list_sessions(hypothesis_id: Optional[str] = Query(default=None)):
    return storage.list_sessions(hypothesis_id=hypothesis_id)


@app.get(f"{PREFIX}/sessions/{{session_id}}", response_model=Session)
def get_session(session_id: str):
    s = storage.get_session(session_id)
    if not s:
        raise HTTPException(404, "Сессия не найдена")
    return s


@app.get(f"{PREFIX}/sessions/{{session_id}}/export")
def export_session(session_id: str, format: str = Query(default="json")):
    s = storage.get_session(session_id)
    if not s:
        raise HTTPException(404, "Сессия не найдена")
    if s.status != "completed":
        raise HTTPException(400, "Сессия ещё не завершена")

    if format == "json":
        return JSONResponse(
            content=s.model_dump(mode="json"),
            headers={"Content-Disposition": f'attachment; filename="session_{session_id[:8]}.json"'},
        )

    # Markdown
    hyp = storage.get_hypothesis(s.hypothesis_id)
    lines = [f"# Результаты фокус-группы\n"]
    if hyp:
        lines.append(f"**Гипотеза:** {hyp.title}")
        lines.append(f"**Тип:** {hyp.type}\n")

    lines.append(f"**Модель:** {s.model_used}  |  **Время:** {s.duration_ms} мс\n")
    lines.append("---\n")

    for r in s.transcript:
        lines.append(f"## Раунд {r.round_number}")
        if r.moderator_opening:
            lines.append(f"*Модератор (вступление):* {r.moderator_opening}\n")
        for utt in r.utterances:
            lines.append(f"### {utt.speaker} [{utt.emotional_reaction}]")
            lines.append(utt.text)
            if utt.key_objections:
                lines.append("\n**Возражения:**")
                for obj in utt.key_objections:
                    lines.append(f"- {obj}")
            if utt.conditions_to_adopt:
                lines.append("\n**Условия принятия:**")
                for cond in utt.conditions_to_adopt:
                    lines.append(f"- {cond}")
            lines.append("")
        if r.moderator_closing:
            lines.append(f"*Модератор (заключение):* {r.moderator_closing}\n")
        lines.append("---\n")

    if s.summary:
        lines.append("## Итоговое резюме\n")
        for seg in s.summary.per_segment:
            lines.append(f"### {seg.segment_id} — {seg.segment_label}")
            lines.append(f"**Предпочтительный вариант:** {seg.preferred_variant}")
            if seg.key_insights:
                lines.append("\n**Ключевые инсайты:**")
                for ins in seg.key_insights:
                    lines.append(f"- {ins}")
            if seg.main_objections:
                lines.append("\n**Главные возражения:**")
                for obj in seg.main_objections:
                    lines.append(f"- {obj}")
            lines.append("")

        lines.append(f"### Общая рекомендация\n{s.summary.overall_recommendation}\n")

        if s.summary.conflicts_between_segments:
            lines.append("### Конфликты между сегментами")
            for c in s.summary.conflicts_between_segments:
                lines.append(f"- {c}")
            lines.append("")

        if s.summary.suggested_next_steps:
            lines.append("### Следующие шаги")
            for step in s.summary.suggested_next_steps:
                lines.append(f"- {step}")

    md_content = "\n".join(lines)
    return PlainTextResponse(
        content=md_content,
        headers={
            "Content-Type": "text/markdown; charset=utf-8",
            "Content-Disposition": f'attachment; filename="session_{session_id[:8]}.md"',
        },
    )


@app.delete(f"{PREFIX}/sessions/{{session_id}}", status_code=204)
def delete_session(session_id: str):
    if not storage.delete_session(session_id):
        raise HTTPException(404, "Сессия не найдена")
