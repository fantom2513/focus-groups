"""
Оркестрация сессии фокус-группы.
run_session() запускается как asyncio.create_task() — не блокирует HTTP.

LLM-вызовы идут через VLLMClient + execute_with_retry — тот же паттерн,
что и в umux-api summary_service (коннектор + ретраи + structured-output
fallback + дружелюбные сообщения об ошибках).
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from ..config import settings
from ..schemas import (
    Session, SessionStatus, TranscriptRound,
    PersonaUtterance, SessionSummary, SegmentSummary,
    LLMRound, LLMSummary, EmotionalReaction,
)
from ..infrastructure.llm.client import VLLMClient, LLMError
from ..infrastructure.llm.retry import execute_with_retry
from .. import storage
from .. import prompt_builder

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Пользовательские сообщения об ошибках LLM (не содержат технических деталей —
# те остаются только в логах). Перенос паттерна из umux summary_service.
# ---------------------------------------------------------------------------
_LLM_ERROR_MESSAGES: dict[str, str] = {
    "TIMEOUT": "Превышено время ожидания ответа от модели",
    "HTTP_ERROR": "Ошибка соединения с LLM-сервисом",
    "NETWORK_ERROR": "Нет связи с LLM-сервисом",
    "INVALID_JSON": "Некорректный ответ модели, попробуйте позже",
    "SCHEMA_MISMATCH": "Некорректный ответ модели, попробуйте позже",
    "STRUCTURED_OUTPUT_UNSUPPORTED": "Некорректный ответ модели, попробуйте позже",
}


def _user_error_message(exc: LLMError) -> str:
    return _LLM_ERROR_MESSAGES.get(exc.code, "Ошибка генерации, попробуйте позже")


def _make_client(structured_output: Optional[bool] = None) -> VLLMClient:
    return VLLMClient(
        url=settings.llm_url,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout_seconds,
        temperature=settings.llm_temperature,
        structured_output=settings.llm_structured_output if structured_output is None else structured_output,
        ssl_verify=settings.llm_ssl_verify,
    )


async def _complete_with_fallback(client: VLLMClient, prompt: str, schema, system: str | None = None):
    """complete_json с retry + structured-output fallback (паттерн из umux summary_service).

    Если модель не поддерживает structured_output (HTTP 422), пересоздаём клиент
    в prompt-only режиме и повторяем весь retry-цикл.
    """
    try:
        return await execute_with_retry(
            lambda: client.complete_json(prompt, schema, system=system),
            max_attempts=3,
        )
    except LLMError as exc:
        if exc.code != "STRUCTURED_OUTPUT_UNSUPPORTED":
            raise
        logger.warning("LLM structured_output не поддерживается, fallback prompt-only")
        fallback = _make_client(structured_output=False)
        try:
            return await execute_with_retry(
                lambda: fallback.complete_json(prompt, schema, system=system),
                max_attempts=3,
            )
        finally:
            await fallback.aclose()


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
        SegmentSummary(
            segment_id=s.segment_id,
            segment_label=s.segment_label,
            preferred_variant=s.preferred_variant,
            key_insights=s.key_insights,
            main_objections=s.main_objections,
        )
        for s in llm_summary.per_segment
    ]
    return SessionSummary(
        per_segment=per_segment,
        overall_recommendation=llm_summary.overall_recommendation,
        conflicts_between_segments=llm_summary.conflicts_between_segments,
        suggested_next_steps=llm_summary.suggested_next_steps,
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
    client = _make_client()

    try:
        try:
            # ── Загрузка данных ──────────────────────────────────────────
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

            # ── Статус: running ──────────────────────────────────────────
            session.status = SessionStatus.running
            session.model_used = settings.llm_model
            storage.update_session(session)

            # ── Системный промпт (один раз для всей сессии) ──────────────
            system_prompt = prompt_builder.build_system_prompt(product, personas)

            # ── Цикл раундов ─────────────────────────────────────────────
            for round_num in range(1, session.rounds_config + 1):
                user_prompt = prompt_builder.build_round_prompt(
                    round_number=round_num,
                    hypothesis=hypothesis,
                    transcript=session.transcript,
                )

                llm_round: LLMRound = await _complete_with_fallback(
                    client, user_prompt, LLMRound, system=system_prompt,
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

            # ── Summary (отдельный вызов, роль аналитика) ────────────────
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

            llm_summary: LLMSummary = await _complete_with_fallback(
                client, summary_user, LLMSummary, system=summary_system,
            )

            session.summary = _build_summary(llm_summary)

            # ── Завершение ────────────────────────────────────────────────
            session.status = SessionStatus.completed
            session.duration_ms = int((time.monotonic() - t_start) * 1000)
            storage.update_session(session)

        except LLMError as e:
            logger.error("Сессия %s: ошибка LLM (%s): %s", session_id, e.code, e)
            session = storage.get_session(session_id)
            if session:
                session.status = SessionStatus.failed
                session.error = _user_error_message(e)
                session.duration_ms = int((time.monotonic() - t_start) * 1000)
                storage.update_session(session)

        except Exception as e:
            logger.error("Сессия %s: непредвиденная ошибка: %s", session_id, e)
            session = storage.get_session(session_id)
            if session:
                session.status = SessionStatus.failed
                session.error = str(e)
                session.duration_ms = int((time.monotonic() - t_start) * 1000)
                storage.update_session(session)
    finally:
        await client.aclose()
