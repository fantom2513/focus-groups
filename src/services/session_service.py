"""
Оркестрация сессии фокус-группы.
run_session() запускается как asyncio.create_task() — не блокирует HTTP.
"""
from __future__ import annotations

import asyncio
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


_FALLBACK_CHAIN: list[str] = ["json_schema", "json_object", "none"]
_SWITCH_CODES = {"SCHEMA_MISMATCH", "STRUCTURED_OUTPUT_UNSUPPORTED", "INVALID_JSON"}
_DEFAULT_FORMAT_MODE = "json_schema"  # proxy-ai.sogaz.ru supports guided decoding


async def _complete_with_fallback(prompt: str, schema, system: str | None = None):
    """json_schema → json_object → prompt-only.

    minimax2.7 и подобные могут не поддерживать json_schema (но возвращают 200, не 422),
    при этом поддерживают json_object. Цепочка покрывает этот случай.
    LLM_RESPONSE_FORMAT_MODE позволяет начать с json_object сразу (для таких моделей).
    """
    start_mode = "none" if not settings.llm_structured_output else _DEFAULT_FORMAT_MODE
    start = _FALLBACK_CHAIN.index(start_mode)
    logger.info("LLM call starting with response_format_mode=%s", start_mode)
    last_exc = None
    for i in range(start, len(_FALLBACK_CHAIN)):
        mode = _FALLBACK_CHAIN[i]
        c = _make_client(mode)
        try:
            result = await execute_with_retry(
                lambda _c=c: _c.complete_json(prompt, schema, system=system),
                max_attempts=3 if mode == "json_schema" else 2,
            )
            if mode != start_mode:
                logger.info("LLM call succeeded with fallback mode=%s", mode)
            return result
        except LLMError as exc:
            last_exc = exc
            if exc.code in _SWITCH_CODES and i < len(_FALLBACK_CHAIN) - 1:
                logger.warning("LLM fallback %s → %s (%s)", mode, _FALLBACK_CHAIN[i + 1], exc.code)
                continue
            raise
        finally:
            await c.aclose()
    raise last_exc or LLMError("SCHEMA_MISMATCH", "All response_format modes exhausted")


def _first_word(name: str) -> str:
    """Return first word of a name, lowercased, stripping parentheses."""
    import re
    # Strip parenthetical suffixes like "(CMO)" and take first space-separated token
    clean = re.sub(r"\(.*?\)", "", name).strip()
    return clean.split()[0].lower() if clean else ""


def _build_utterances(
    llm_round: LLMRound,
    persona_map: dict[str, str],
    persona_code_map: dict[str, str] | None = None,
) -> list[PersonaUtterance]:
    """Map LLM turns to PersonaUtterances.

    Matching priority:
    1. Exact code match: turn.persona_label == "P1" → persona_code_map["P1"]
    2. Normalized name fallback: first word of label matches first word of persona name
    3. No match → persona_id="" + warning log
    """
    if persona_code_map is None:
        persona_code_map = {}

    result = []
    for turn in llm_round.persona_turns:
        persona_id = ""

        # 1. Primary: exact code match (P1, P2, …)
        label = turn.persona_label.strip()
        if label in persona_code_map:
            persona_id = persona_code_map[label]
        else:
            # 2. Fallback: normalized first-word name match
            label_first = _first_word(label)
            for pid, pname in persona_map.items():
                if label_first and label_first == _first_word(pname):
                    persona_id = pid
                    break

        if not persona_id:
            logger.warning("Persona label %r not matched, skipping turn attribution", label)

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


async def enqueue_session(session_id: str) -> None:
    """Enqueue a session for processing. Currently delegates to create_task; swap body for ARQ/Celery later."""
    import asyncio
    asyncio.create_task(run_session(session_id))


async def run_session(session_id: str) -> None:
    from ..database import BackgroundSessionLocal

    t_start = time.monotonic()
    session: Optional[Session] = None

    try:
        # ── ФАЗА READ — открыть bg-сессию, прочитать все данные, закрыть до LLM ──
        async with BackgroundSessionLocal() as bg:
            session = await storage.get_session(bg, session_id)
            if session is None:
                return
            hypothesis = await storage.get_hypothesis(bg, session.hypothesis_id)
            if hypothesis is None:
                raise ValueError(f"Гипотеза {session.hypothesis_id} не найдена")

            product = await storage.get_product(bg, hypothesis.product_id)
            if product is None:
                raise ValueError(f"Продукт {hypothesis.product_id} не найден")

            personas = [await storage.get_persona(bg, pid) for pid in session.persona_ids]
            personas = [p for p in personas if p is not None]
            if not personas:
                raise ValueError("Не найдено ни одной персоны")

            persona_map = {p.id: p.name for p in personas}
            # Stable P1, P2, … codes — order follows session.persona_ids to be deterministic
            persona_code_map = {f"P{i + 1}": pid for i, pid in enumerate(session.persona_ids)}
            is_ab = len(hypothesis.variants) > 1

            session.status = SessionStatus.running
            session.model_used = settings.llm_model
            session = await storage.update_session(bg, session)
        # bg сессия закрыта — готовы к LLM-вызовам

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
                    user_prompt, LLMFinalRoundAB, system=system_prompt,
                )
                utterances = _build_utterances(llm_final, persona_map, persona_code_map)
                final_votes = llm_final.votes
                session.transcript.append(TranscriptRound(
                    round_number=round_num,
                    moderator_opening=llm_final.moderator_opening,
                    utterances=utterances,
                    moderator_closing=llm_final.moderator_closing,
                ))
            else:
                llm_round: LLMRound = await _complete_with_fallback(
                    user_prompt, LLMRound, system=system_prompt,
                )
                utterances = _build_utterances(llm_round, persona_map, persona_code_map)
                session.transcript.append(TranscriptRound(
                    round_number=round_num,
                    moderator_opening=llm_round.moderator_opening,
                    utterances=utterances,
                    moderator_closing=llm_round.moderator_closing,
                ))

            # ФАЗА WRITE — сохранить транскрипт после каждого раунда
            async with BackgroundSessionLocal() as bg:
                session_fresh = await storage.get_session(bg, session_id)
                if session_fresh:
                    session_fresh.transcript = session.transcript
                    session = await storage.update_session(bg, session_fresh)

            if not is_final and settings.llm_cooldown_seconds > 0:
                await asyncio.sleep(settings.llm_cooldown_seconds)

        # ── Summary ───────────────────────────────────────────────────
        if settings.llm_cooldown_seconds > 0:
            await asyncio.sleep(settings.llm_cooldown_seconds)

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
                summary_user, LLMABSummary, system=summary_system,
            )
            session.summary = _build_ab_summary(final_votes, llm_ab, len(personas))
            logger.info(
                "Session %s A/B: winner=%s confidence=%s votes=%s",
                session_id[:8], session.summary.winner,
                session.summary.confidence, session.summary.vote_counts,
            )
        else:
            llm_disc: LLMDiscoverySummary = await _complete_with_fallback(
                summary_user, LLMDiscoverySummary, system=summary_system,
            )
            session.summary = _build_discovery_summary(llm_disc)
            logger.info(
                "Session %s discovery: rq=%r themes=%d tensions=%d",
                session_id[:8],
                session.summary.research_question[:60],
                len(session.summary.themes),
                len(session.summary.tensions),
            )

        # ФАЗА WRITE — финальный статус completed
        async with BackgroundSessionLocal() as bg:
            session_fresh = await storage.get_session(bg, session_id)
            if session_fresh:
                session_fresh.status = SessionStatus.completed
                session_fresh.summary = session.summary
                session_fresh.transcript = session.transcript
                session_fresh.duration_ms = int((time.monotonic() - t_start) * 1000)
                session_fresh.model_used = session.model_used
                await storage.update_session(bg, session_fresh)

    except LLMError as e:
        logger.error("Сессия %s: ошибка LLM (%s): %s", session_id, e.code, e)
        async with BackgroundSessionLocal() as bg:
            session_err = await storage.get_session(bg, session_id)
            if session_err:
                session_err.status = SessionStatus.failed
                session_err.error = _user_error_message(e)
                session_err.duration_ms = int((time.monotonic() - t_start) * 1000)
                await storage.update_session(bg, session_err)

    except Exception as e:
        logger.error("Сессия %s: непредвиденная ошибка: %s", session_id, e, exc_info=True)
        async with BackgroundSessionLocal() as bg:
            session_err = await storage.get_session(bg, session_id)
            if session_err:
                session_err.status = SessionStatus.failed
                session_err.error = str(e)
                session_err.duration_ms = int((time.monotonic() - t_start) * 1000)
                await storage.update_session(bg, session_err)
