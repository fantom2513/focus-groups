"""Роуты сессий фокус-групп: запуск, статус, экспорт."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse

from .. import storage
from ..schemas import Session, SessionCreate
from ..services import session_service

router = APIRouter()


@router.post("/sessions", response_model=Session, status_code=201)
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


@router.get("/sessions", response_model=list[Session])
def list_sessions(hypothesis_id: Optional[str] = Query(default=None)):
    return storage.list_sessions(hypothesis_id=hypothesis_id)


@router.get("/sessions/{session_id}", response_model=Session)
def get_session(session_id: str):
    s = storage.get_session(session_id)
    if not s:
        raise HTTPException(404, "Сессия не найдена")
    return s


@router.get("/sessions/{session_id}/export")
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


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: str):
    if not storage.delete_session(session_id):
        raise HTTPException(404, "Сессия не найдена")
