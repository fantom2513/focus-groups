"""
Оркестрация сессии фокус-группы.
run_session() запускается как asyncio.create_task() — не блокирует HTTP.
"""
from __future__ import annotations

import time
import asyncio
from typing import Optional

from config import settings
from schemas import (
    Session, SessionStatus, TranscriptRound,
    PersonaUtterance, SessionSummary, SegmentSignals,
    LLMRound, LLMSummary, EmotionalReaction,
)
import storage
import prompt_builder
import llm_client


def _build_utterances(llm_round: LLMRound, persona_map: dict[str, str]) -> list[PersonaUtterance]:
    """Конвертирует LLMRound.persona_turns в список PersonaUtterance."""
    result = []
    for turn in llm_round.persona_turns:
        # Ищем persona_id по имени (нечувствительно к регистру)
        persona_id = ""
        for pid, pname in persona_map.items():
            if pname.lower() in turn.persona_label.lower() or turn.persona_label.lower() in pname.lower():
                persona_id = pid
                break

        # Убеждаемся что emotional_reaction — корректный enum
        try:
            reaction = EmotionalReaction(turn.emotional_reaction)
        except ValueError:
            reaction = EmotionalReaction.neutral

        result.append(PersonaUtterance(
            speaker=turn.persona_label,
            persona_id=persona_id,
            text=turn.text,
            emotional_reaction=reaction,
            key_objections=turn.key_objections,
            conditions_to_adopt=turn.conditions_to_adopt,
        ))
    return result


def _build_summary(llm_summary: LLMSummary) -> SessionSummary:
    per_segment = [
        SegmentSignals(
            segment_id=s.segment_id,
            segment_label=s.segment_label,
            signals=s.signals,
            concerns=s.concerns,
            leaning=s.leaning,
        )
        for s in llm_summary.per_segment
    ]
    return SessionSummary(
        research_question=llm_summary.research_question,
        per_segment=per_segment,
        themes=llm_summary.themes,
        tensions=llm_summary.tensions,
        what_this_shows=llm_summary.what_this_shows,
        what_this_cannot_show=llm_summary.what_this_cannot_show,
        next_steps=llm_summary.next_steps,
    )


async def run_session(session_id: str) -> None:
    """
    Основная логика сессии. Запускается как фоновая задача.
    При любой ошибке переводит сессию в статус failed — сервис не падает.
    """
    session: Optional[Session] = storage.get_session(session_id)
    if session is None:
        return

    t_start = time.monotonic()

    try:
        # ── Загрузка данных ──────────────────────────────────────────────
        hypothesis = storage.get_hypothesis(session.hypothesis_id)
        if hypothesis is None:
            raise ValueError(f"Гипотеза {session.hypothesis_id} не найдена")

        product = storage.get_product(hypothesis.product_id)
        if product is None:
            raise ValueError(f"Продукт {hypothesis.product_id} не найден")

        personas = [storage.get_persona(pid) for pid in session.persona_ids]
        personas = [p for p in personas if p is not None]
        if not personas:
            raise ValueError("Не найдено ни одной персоны")

        # Словарь id → имя для маппинга реплик
        persona_map = {p.id: p.name for p in personas}

        # ── Статус: running ──────────────────────────────────────────────
        session.status = SessionStatus.running
        session.model_used = settings.ollama_model
        storage.update_session(session)

        # ── Системный промпт (один раз для всей сессии) ──────────────────
        system_prompt = prompt_builder.build_system_prompt(product, personas)

        # ── Цикл раундов ─────────────────────────────────────────────────
        for round_num in range(1, session.rounds_config + 1):
            user_prompt = prompt_builder.build_round_prompt(
                round_number=round_num,
                hypothesis=hypothesis,
                transcript=session.transcript,
            )

            # Вызов LLM (синхронный httpx — запускаем в executor чтобы не блокировать event loop)
            llm_round: LLMRound = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda sp=system_prompt, up=user_prompt: llm_client.complete_json(sp, up, LLMRound),
            )

            utterances = _build_utterances(llm_round, persona_map)

            transcript_round = TranscriptRound(
                round_number=round_num,
                moderator_opening=llm_round.moderator_opening,
                utterances=utterances,
                moderator_closing=llm_round.moderator_closing,
            )
            session.transcript.append(transcript_round)

            # Сохраняем промежуточный результат — UI видит прогресс
            storage.update_session(session)

        # ── Summary (отдельный вызов, роль аналитика) ────────────────────
        summary_system = (
            "Ты — аналитик исследований пользователей. Анализируй синтетический транскрипт "
            "фокус-группы и формируй структурированный аналитический отчёт. "
            "Не приписывай результатам статистическую значимость."
        )
        summary_user = prompt_builder.build_summary_prompt(
            hypothesis=hypothesis,
            personas=personas,
            transcript=session.transcript,
        )

        llm_summary: LLMSummary = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: llm_client.complete_json(summary_system, summary_user, LLMSummary),
        )

        print(f"[SUMMARY RAW] {llm_summary.model_dump_json(indent=None)[:600]}")
        session.summary = _build_summary(llm_summary)
        print(f"[SUMMARY BUILT] research_question={session.summary.research_question!r} "
              f"themes={len(session.summary.themes)} tensions={len(session.summary.tensions)} "
              f"segments={len(session.summary.per_segment)}")

        # ── Завершение ───────────────────────────────────────────────────
        session.status = SessionStatus.completed
        session.duration_ms = int((time.monotonic() - t_start) * 1000)
        storage.update_session(session)

    except Exception as e:
        session = storage.get_session(session_id)
        if session:
            session.status = SessionStatus.failed
            session.error = str(e)
            session.duration_ms = int((time.monotonic() - t_start) * 1000)
            storage.update_session(session)
