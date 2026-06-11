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
    PersonaAssessment,
    LLMRound, LLMFinalRoundAB, LLMDiscoverySummary, LLMABSummary,
    EmotionalReaction,
)
from ..infrastructure.llm.client import VLLMClient, LLMError, ResponseFormatMode
from ..infrastructure.llm.retry import execute_with_retry
from ..infrastructure.embeddings.client import EmbeddingClient, EmbeddingError
from ..infrastructure.reranker.client import RerankerClient, RerankerError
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

_FALLBACK_CHAIN: list[str] = ["json_schema", "json_object", "none"]
_SWITCH_CODES = {"SCHEMA_MISMATCH", "STRUCTURED_OUTPUT_UNSUPPORTED", "INVALID_JSON"}


def _user_error_message(exc: LLMError) -> str:
    return _LLM_ERROR_MESSAGES.get(exc.code, "Ошибка генерации, попробуйте позже")


def _make_client(mode: ResponseFormatMode = "json_schema", temperature: float | None = None) -> VLLMClient:
    effective_mode: ResponseFormatMode = mode if settings.llm_structured_output else "none"
    return VLLMClient(
        url=settings.llm_url,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout_seconds,
        temperature=temperature if temperature is not None else settings.llm_temperature,
        response_format_mode=effective_mode,
        ssl_verify=settings.llm_ssl_verify,
        seed=settings.llm_seed,
    )


async def _complete_with_fallback(client: VLLMClient, prompt: str, schema, system: str | None = None):
    """json_schema → json_object → none, начиная с режима клиента."""
    start_mode = client.response_format_mode
    start = _FALLBACK_CHAIN.index(start_mode) if start_mode in _FALLBACK_CHAIN else 0
    logger.info("LLM call starting with response_format_mode=%s", start_mode)
    last_exc = None
    for i in range(start, len(_FALLBACK_CHAIN)):
        mode = _FALLBACK_CHAIN[i]
        c = client if mode == start_mode else _make_client(mode, temperature=client.temperature)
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
            if c is not client:
                await c.aclose()
            if exc.code in _SWITCH_CODES and i < len(_FALLBACK_CHAIN) - 1:
                logger.warning("LLM fallback %s → %s (%s)", mode, _FALLBACK_CHAIN[i + 1], exc.code)
                continue
            raise
    raise last_exc or LLMError("SCHEMA_MISMATCH", "All response_format modes exhausted")


def _build_utterances(
    llm_round: LLMRound,
    persona_map: dict[str, str],
    label_map: dict[str, str],
) -> list[PersonaUtterance]:
    result = []
    for turn in llm_round.persona_turns:
        # Primary: match P1/P2/… as instructed in system.j2
        persona_id = label_map.get(turn.persona_label.strip(), "")
        # Fallback: substring match by name
        if not persona_id:
            for pid, pname in persona_map.items():
                if pname.lower() in turn.persona_label.lower() or turn.persona_label.lower() in pname.lower():
                    persona_id = pid
                    break
        if not persona_id:
            logger.warning("Persona label %r not matched", turn.persona_label)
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
        hypothesis_verdict=llm.hypothesis_verdict,
        research_question=llm.research_question,
        persona_assessments=[
            PersonaAssessment(
                persona_label=a.persona_label,
                likert_score=max(1, min(5, a.likert_score)),
                key_quote=a.key_quote,
            )
            for a in llm.persona_assessments
        ],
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


def _summary_to_text(summary: SessionSummary) -> str:
    """Converts SessionSummary to a plain-text string for the reranker."""
    parts = []
    if summary.research_question:
        parts.append(summary.research_question)
    if summary.winner:
        parts.append(f"Победитель: {summary.winner} (уверенность: {summary.confidence})")
    for theme in summary.themes:
        parts.append(theme)
    for t in summary.tensions:
        if hasattr(t, "title"):
            parts.append(t.title)
    parts.extend(summary.why_it_worked)
    parts.extend(summary.what_didnt_work)
    if summary.recommendation:
        parts.append(summary.recommendation)
    return "\n".join(parts)


async def _build_rag_context(
    hypothesis_id: str,
    hypothesis_text: str,
    embed_client: EmbeddingClient,
    reranker_client: RerankerClient,
) -> list[str]:
    """Embeds hypothesis, saves it, finds similar, reranks, returns top-N summaries."""
    from ..database import BackgroundSessionLocal

    try:
        embedding = await embed_client.embed(hypothesis_text)
    except EmbeddingError as e:
        logger.warning("RAG: embedding failed, skipping: %s", e)
        return []

    async with BackgroundSessionLocal() as db:
        await storage.save_hypothesis_embedding(db, hypothesis_id, embedding)
        await db.commit()

    async with BackgroundSessionLocal() as db:
        similar = await storage.find_similar_hypotheses(
            db, embedding, exclude_id=hypothesis_id, top_k=settings.rag_top_k
        )

    if not similar:
        return []

    candidate_texts: list[str] = []
    async with BackgroundSessionLocal() as db:
        for hyp in similar:
            sessions = await storage.list_sessions(db, hypothesis_id=hyp.id)
            completed = [s for s in sessions if s.status == SessionStatus.completed and s.summary]
            if completed:
                latest = max(completed, key=lambda s: s.created_at)
                text = _summary_to_text(latest.summary)
                if text.strip():
                    candidate_texts.append(text)

    if not candidate_texts:
        return []

    try:
        ranked = await reranker_client.rerank(query=hypothesis_text, documents=candidate_texts)
    except RerankerError as e:
        logger.warning("RAG: reranker failed, using top-K order: %s", e)
        ranked = [(i, 0.0) for i in range(len(candidate_texts))]

    top_n = ranked[: settings.rag_top_n]
    result = [candidate_texts[idx] for idx, _score in top_n]
    logger.info("RAG: %d candidates → %d summaries passed to prompt", len(candidate_texts), len(result))
    return result


def _compute_input_hash(hypothesis_id: str, persona_ids: list, rounds_config: int) -> str:
    import hashlib
    import json
    key = json.dumps(
        {"h": hypothesis_id, "p": sorted(persona_ids), "r": rounds_config},
        sort_keys=True,
    )
    return hashlib.sha256(key.encode()).hexdigest()[:64]


async def enqueue_session(session_id: str) -> None:
    """Enqueue a session for processing. Currently delegates to create_task; swap body for ARQ/Celery later."""
    asyncio.create_task(run_session(session_id))


async def run_session(session_id: str) -> None:
    from ..database import BackgroundSessionLocal

    t_start = time.monotonic()
    client = _make_client("json_schema")
    summary_client = _make_client("json_schema", temperature=settings.llm_summary_temperature)

    embed_client: EmbeddingClient | None = None
    reranker_client: RerankerClient | None = None
    if settings.rag_enabled:
        embed_client = EmbeddingClient(
            url=settings.embedding_url,
            model=settings.embedding_model,
            api_key=settings.embedding_api_key,
        )
        reranker_client = RerankerClient(
            url=settings.reranker_url,
            model=settings.reranker_model,
            api_key=settings.reranker_api_key,
        )

    try:
        # ── ФАЗА READ ────────────────────────────────────────────────
        async with BackgroundSessionLocal() as bg:
            session = await storage.get_session(bg, session_id)
            if session is None:
                return

            # Exact cache: если те же входы уже дали completed-сессию — копируем результат
            input_hash = _compute_input_hash(
                session.hypothesis_id, session.persona_ids, session.rounds_config
            )
            cached = await storage.find_completed_session_by_hash(bg, input_hash, exclude_id=session_id)
            if cached:
                session.transcript = cached.transcript
                session.summary = cached.summary
                session.status = SessionStatus.completed
                session.input_hash = input_hash
                session.model_used = cached.model_used
                session.duration_ms = 0
                await storage.update_session(bg, session)
                await bg.commit()
                logger.info("Session %s: cache hit from %s", session_id[:8], cached.id[:8])
                return
            session.input_hash = input_hash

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
            label_map = {f"P{i+1}": p.id for i, p in enumerate(personas)}
            is_ab = len(hypothesis.variants) > 1
            session.status = SessionStatus.running
            session.model_used = settings.llm_model
            session = await storage.update_session(bg, session)
            await bg.commit()
        # bg сессия закрыта — готовы к LLM-вызовам

        similar_summaries: list[str] | None = None
        if settings.rag_enabled and embed_client and reranker_client:
            hypothesis_text = f"{hypothesis.title}. {hypothesis.context or ''}".strip()
            similar_summaries = await _build_rag_context(
                hypothesis_id=hypothesis.id,
                hypothesis_text=hypothesis_text,
                embed_client=embed_client,
                reranker_client=reranker_client,
            )

        system_prompt = prompt_builder.build_system_prompt(product, personas, similar_summaries=similar_summaries)

        # ── Раунды ───────────────────────────────────────────────────
        final_votes: list[PersonaVote] = []

        for round_num in range(1, session.rounds_config + 1):
            user_prompt = prompt_builder.build_round_prompt(
                round_number=round_num,
                hypothesis=hypothesis,
                transcript=session.transcript,
            )
            is_final = (round_num == session.rounds_config)

            if is_ab and is_final:
                llm_final: LLMFinalRoundAB = await _complete_with_fallback(
                    summary_client, user_prompt, LLMFinalRoundAB, system=system_prompt,
                )
                utterances = _build_utterances(llm_final, persona_map, label_map)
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
                utterances = _build_utterances(llm_round, persona_map, label_map)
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
                    await bg.commit()

            if not is_final and settings.llm_cooldown_seconds > 0:
                await asyncio.sleep(settings.llm_cooldown_seconds)

        # ── Summary ──────────────────────────────────────────────────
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
                summary_client, summary_user, LLMABSummary, system=summary_system,
            )
            session.summary = _build_ab_summary(final_votes, llm_ab, len(personas))
            logger.info(
                "Session %s A/B: winner=%s confidence=%s votes=%s",
                session_id[:8], session.summary.winner,
                session.summary.confidence, session.summary.vote_counts,
            )
        else:
            llm_disc: LLMDiscoverySummary = await _complete_with_fallback(
                summary_client, summary_user, LLMDiscoverySummary, system=summary_system,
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
                session_fresh.input_hash = session.input_hash
                await storage.update_session(bg, session_fresh)
                await bg.commit()

    except LLMError as e:
        logger.error("Сессия %s: ошибка LLM (%s): %s", session_id, e.code, e)
        async with BackgroundSessionLocal() as bg:
            session_err = await storage.get_session(bg, session_id)
            if session_err:
                session_err.status = SessionStatus.failed
                session_err.error = _user_error_message(e)
                session_err.duration_ms = int((time.monotonic() - t_start) * 1000)
                await storage.update_session(bg, session_err)
                await bg.commit()

    except Exception as e:
        logger.error("Сессия %s: непредвиденная ошибка: %s", session_id, e, exc_info=True)
        async with BackgroundSessionLocal() as bg:
            session_err = await storage.get_session(bg, session_id)
            if session_err:
                session_err.status = SessionStatus.failed
                session_err.error = str(e)
                session_err.duration_ms = int((time.monotonic() - t_start) * 1000)
                await storage.update_session(bg, session_err)
                await bg.commit()

    finally:
        await client.aclose()
        await summary_client.aclose()
        if embed_client:
            await embed_client.aclose()
        if reranker_client:
            await reranker_client.aclose()
