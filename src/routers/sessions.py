"""Роуты сессий фокус-групп: запуск, статус, экспорт."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from .. import storage
from ..schemas import Session, SessionCreate
from ..services import session_service

router = APIRouter()


@router.post("/sessions", response_model=Session, status_code=201)
async def create_session(body: SessionCreate, db: AsyncSession = Depends(get_db)):
    if not await storage.get_hypothesis(db, body.hypothesis_id):
        raise HTTPException(404, "Гипотеза не найдена")
    for pid in body.persona_ids:
        if not await storage.get_persona(db, pid):
            raise HTTPException(404, f"Персона {pid} не найдена")

    session = Session(
        id=str(uuid4()),
        created_at=datetime.now(timezone.utc),
        hypothesis_id=body.hypothesis_id,
        persona_ids=body.persona_ids,
        rounds_config=body.rounds,
    )
    await storage.create_session(db, session)
    await session_service.enqueue_session(session.id)
    return session


@router.get("/sessions", response_model=list[Session])
async def list_sessions(
    hypothesis_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    return await storage.list_sessions(db, hypothesis_id=hypothesis_id)


@router.get("/sessions/{session_id}", response_model=Session)
async def get_session(session_id: str, db: AsyncSession = Depends(get_db)):
    s = await storage.get_session(db, session_id)
    if not s:
        raise HTTPException(404, "Сессия не найдена")
    return s


@router.get("/sessions/{session_id}/export")
async def export_session(
    session_id: str,
    format: str = Query(default="json"),
    db: AsyncSession = Depends(get_db),
):
    s = await storage.get_session(db, session_id)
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
    hyp = await storage.get_hypothesis(db, s.hypothesis_id)
    lines = ["# Результаты фокус-группы\n"]
    if hyp:
        lines.append(f"**Гипотеза:** {hyp.title}")
        lines.append(f"**Тип:** {hyp.type}\n")
    lines.append(f"**Модель:** {s.model_used}  |  **Время:** {s.duration_ms} мс\n")
    lines.append("---\n")

    for r in s.transcript:
        lines.append(f"## Раунд {r.round_number}")
        if r.moderator_opening:
            lines.append(f"*Модератор:* {r.moderator_opening}\n")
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
            lines.append(f"*Модератор (итог):* {r.moderator_closing}\n")
        lines.append("---\n")

    if s.summary:
        sm = s.summary
        lines.append("## Исследовательский отчёт\n")

        if sm.research_question:
            lines.append(f"**Вопрос исследования:** {sm.research_question}\n")

        if sm.tensions:
            lines.append("### Противоречия и напряжения")
            for t in sm.tensions:
                lines.append(f"- {t}")
            lines.append("")

        if sm.themes:
            lines.append("### Ключевые темы")
            for th in sm.themes:
                lines.append(f"- {th}")
            lines.append("")

        for seg in sm.per_segment:
            lines.append(f"### {seg.segment_id} — {seg.segment_label}")
            if seg.leaning:
                lines.append(f"*Склонялись к:* {seg.leaning}")
            if seg.signals:
                lines.append("\n**Сигналы:**")
                for sig in seg.signals:
                    lines.append(f"- {sig}")
            if seg.concerns:
                lines.append("\n**Опасения:**")
                for con in seg.concerns:
                    lines.append(f"- {con}")
            lines.append("")

        if sm.what_this_shows:
            lines.append("### Что показывает исследование")
            for item in sm.what_this_shows:
                lines.append(f"- {item}")
            lines.append("")

        if sm.what_this_cannot_show:
            lines.append("### Что исследование не может показать")
            for item in sm.what_this_cannot_show:
                lines.append(f"- {item}")
            lines.append("")

        if sm.next_steps:
            lines.append("### Следующие шаги")
            for step in sm.next_steps:
                lines.append(f"- {step}")

    return PlainTextResponse(
        content="\n".join(lines),
        headers={
            "Content-Type": "text/markdown; charset=utf-8",
            "Content-Disposition": f'attachment; filename="session_{session_id[:8]}.md"',
        },
    )


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str, db: AsyncSession = Depends(get_db)):
    if not await storage.delete_session(db, session_id):
        raise HTTPException(404, "Сессия не найдена")
