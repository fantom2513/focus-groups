"""
Оркестрация сессии фокус-группы.
run_session() запускается как asyncio.create_task() — не блокирует HTTP.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from ..config import settings
from ..schemas import (
    Session, SessionStatus, TranscriptRound,
    PersonaUtterance, PersonaVote, SessionSummary, SegmentSignals,
    LLMRound, LLMFinalRoundAB, LLMDiscoverySummary, LLMABSummary,
    EmotionalReaction,
)
from ..infrastructure.llm.client import VLLMClient, LLMError, ResponseFormatMode
from ..infrastructure.llm.retry import execute_with_retry
from .. import storage
from .. import prompt_builder

logger = logging.getLogger(__name__)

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


def _make_client(mode: ResponseFormatMode = "json_schema") -> VLLMClient:
    # Если VLLM_STRUCTURED_OUTPUT=false — сразу уходим в none
    effective_mode: ResponseFormatMode = mode if settings.llm_structured_output else "none"
    return VLLMClient(
        url=settings.llm_url,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout_seconds,
        temperature=settings.llm_temperature,
        response_format_mode=effective_mode,
        ssl_verify=settings.llm_ssl_verify,
    )


async def _complete_with_fallback(client: VLLMClient, prompt: str, schema, system: str | None = None):
    """json_schema → json_object → prompt-only.

    minimax2.7 и подобные могут не поддерживать json_schema (но возвращают 200, не 422),
    при этом поддерживают json_object. Цепочка покрывает этот случай.
    """
    _FALLBACK_CHAIN: list[ResponseFormatMode] = ["json_schema", "json_object", "none"]

    for i, mode in enumerate(_FALLBACK_CHAIN):
        if mode == client.response_format_mode or (i == 0 and client.response_format_mode == "json_schema"):
            c = client if mode == client.response_format_mode else _make_client(mode)
            try:
                result = await execute_with_retry(
                    lambda _c=c: _c.complete_json(prompt, schema, system=system),
                    max_attempts=2 if mode != "json_schema" else 3,
                )
                if c is not client:
                    await c.aclose()
                return result
            except LLMError as exc:
                if c is not client:
                    await c.aclose()
                if exc.code in ("STRUCTURED_OUTPUT_UNSUPPORTED", "SCHEMA_MISMATCH") and i < len(_FALLBACK_CHAIN) - 1:
                    logger.warning("LLM fallback %s → %s (%s)", mode, _FALLBACK_CHAIN[i + 1], exc.code)
                    continue
                raise
    raise LLMError("SCHEMA_MISMATCH", "All response_format modes exhausted")


def _build_utterances(llm_round: LLMRound, persona_map: dict[str, str]) -> list[PersonaUtterance]:
    result = []
    for turn in llm_round.persona_turns:
        persona_id = ""
        for pid, pname in persona_map.items():
            if pname.lower() in turn.persona_label.lower() or turn.persona_label.lower() in pname.lower():
                persona_id = pid
                break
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


def _aggregate_votes(
    votes: list[PersonaVote],
    total_participants: int,
) -> tuple[str, str, dict[str, int], list[str]]:
    """Агрегирует голоса в коде — никакого LLM-пересчёта.

    B2: ничья → нет победителя, уверенность low.
    B3: уверенность из объективных сигналов (отрыв, полнота данных).
    Returns: (winner, confidence, vote_counts, missing_labels)
    """
    vote_counts: dict[str, int] = {}
    for v in votes:
        vote_counts[v.winner] = vote_counts.get(v.winner, 0) + 1

    total_votes = sum(vote_counts.values())
    missing_count = max(0, total_participants - total_votes)

    if not vote_counts:
        return "", "low", {}, []

    top = sorted(vote_counts.items(), key=lambda x: -x[1])

    # B2: ничья — явного победителя нет
    is_tie = len(top) >= 2 and top[0][1] == top[1][1]
    if is_tie:
        return "", "low", vote_counts, []

    winner = top[0][0]
    winner_share = top[0][1] / total_votes if total_votes else 0

    # B3: уверенность из объективных сигналов
    if missing_count > 0:
        confidence = "low"          # потерянный голос мог изменить исход
    elif winner_share >= 0.75:
        confidence = "high"
    elif winner_share >= 0.6:
        confidence = "medium"
    else:
        confidence = "low"

    return winner, confidence, vote_counts, []


def _build_discovery_summary(llm: LLMDiscoverySummary) -> SessionSummary:
    return SessionSummary(
        summary_type="discovery",
        research_question=llm.research_question,
        per_segment=[
            SegmentSignals(
                segment_id=s.segment_id,
                segment_label=s.segment_label,
                signals=s.signals,
                concerns=s.concerns,
                leaning=s.leaning,
            )
            for s in llm.per_segment
        ],
        themes=llm.themes,
        tensions=llm.tensions,
        what_this_shows=llm.what_this_shows,
        what_this_cannot_show=llm.what_this_cannot_show,
        next_steps=llm.next_steps,
    )


def _build_ab_summary(
    votes: list[PersonaVote],
    llm: LLMABSummary,
    total_participants: int,
) -> SessionSummary:
    winner, confidence, vote_counts, unstable = _aggregate_votes(votes, total_participants)
    return SessionSummary(
        summary_type="ab",
        winner=winner,
        confidence=confidence,
        vote_counts=vote_counts,
        votes=votes,
        unstable_personas=unstable,
        why_it_worked=llm.why_it_worked,
        what_didnt_work=llm.what_didnt_work,
        per_segment=[
            SegmentSignals(
                segment_id=s.segment_id,
                segment_label=s.segment_label,
                signals=s.signals,
                concerns=s.concerns,
                leaning=s.leaning,
            )
            for s in llm.per_segment
        ],
        risks=llm.risks,
        recommendation=llm.recommendation,
        what_this_cannot_show=llm.what_this_cannot_show,
        total_participants_expected=total_participants,
    )


async def run_session(session_id: str) -> None:
    session: Optional[Session] = storage.get_session(session_id)
    if session is None:
        return

    t_start = time.monotonic()
    client = _make_client("json_schema")

    try:
        try:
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

            persona_map = {p.id: p.name for p in personas}
            is_ab = len(hypothesis.variants) > 1

            session.status = SessionStatus.running
            session.model_used = settings.llm_model
            storage.update_session(session)

            system_prompt = prompt_builder.build_system_prompt(product, personas)

            # ── Раунды ────────────────────────────────────────────────────
            final_votes: list[PersonaVote] = []

            for round_num in range(1, session.rounds_config + 1):
                user_prompt = prompt_builder.build_round_prompt(
                    round_number=round_num,
                    hypothesis=hypothesis,
                    transcript=session.transcript,
                )
                is_final = (round_num == session.rounds_config)

                # Финальный раунд A/B использует расширенную схему с голосованием
                if is_ab and is_final:
                    llm_final: LLMFinalRoundAB = await _complete_with_fallback(
                        client, user_prompt, LLMFinalRoundAB, system=system_prompt,
                    )
                    utterances = _build_utterances(llm_final, persona_map)
                    final_votes = llm_final.votes
                    session.transcript.append(TranscriptRound(
                        round_number=round_num,
                        moderator_opening=llm_final.moderator_opening,
                        utterances=utterances,
                        moderator_closing=llm_final.moderator_closing,
                    ))
                else:
                    llm_round: LLMRound = await _complete_with_fallback(
                        client, user_prompt, LLMRound, system=system_prompt,
                    )
                    utterances = _build_utterances(llm_round, persona_map)
                    session.transcript.append(TranscriptRound(
                        round_number=round_num,
                        moderator_opening=llm_round.moderator_opening,
                        utterances=utterances,
                        moderator_closing=llm_round.moderator_closing,
                    ))

                storage.update_session(session)

            # ── Summary ───────────────────────────────────────────────────
            summary_system = (
                "Ты — UX-исследователь, пишущий аналитический отчёт. "
                "Не приписывай результатам статистическую значимость. "
                "Твоя роль: доказательства и инсайты, не решения за команду."
            )
            summary_user = prompt_builder.build_summary_prompt(
                hypothesis=hypothesis,
                personas=personas,
                transcript=session.transcript,
            )

            if is_ab:
                llm_ab: LLMABSummary = await _complete_with_fallback(
                    client, summary_user, LLMABSummary, system=summary_system,
                )
                session.summary = _build_ab_summary(final_votes, llm_ab, len(personas))
                logger.info(
                    "Session %s A/B: winner=%s confidence=%s votes=%s",
                    session_id[:8], session.summary.winner,
                    session.summary.confidence, session.summary.vote_counts,
                )
            else:
                llm_disc: LLMDiscoverySummary = await _complete_with_fallback(
                    client, summary_user, LLMDiscoverySummary, system=summary_system,
                )
                session.summary = _build_discovery_summary(llm_disc)
                logger.info(
                    "Session %s discovery: rq=%r themes=%d tensions=%d",
                    session_id[:8],
                    session.summary.research_question[:60],
                    len(session.summary.themes),
                    len(session.summary.tensions),
                )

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
            logger.error("Сессия %s: непредвиденная ошибка: %s", session_id, e, exc_info=True)
            session = storage.get_session(session_id)
            if session:
                session.status = SessionStatus.failed
                session.error = str(e)
                session.duration_ms = int((time.monotonic() - t_start) * 1000)
                storage.update_session(session)
    finally:
        await client.aclose()
