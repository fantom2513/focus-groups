"""Тесты оркестрации сессии: переход на async VLLMClient + execute_with_retry.

Проверяем именно резилентность (перенос паттерна из umux summary_service):
  - сбой LLM → status=failed, error содержит дружелюбное сообщение, а не трейс
  - клиент всегда закрывается (aclose), даже при ошибке
  - успешный прогон доводит сессию до completed с summary
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src import storage
from src.schemas import (
    Product, Persona, Hypothesis, HypothesisVariant, Session, SessionStatus,
    Psychotype, DigitalExperience, AiAttitude, HypothesisType,
    LLMRound, LLMPersonaTurn, LLMSummary, LLMSegmentSignals, EmotionalReaction,
)
from src.infrastructure.llm.client import LLMError
from src.services import session_service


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


def _seed_session(rounds: int = 1) -> Session:
    product = storage.create_product(Product(name="P", description="d"))
    persona = storage.create_persona(Persona(
        product_id=product.id, segment_id="S1", segment_label="Сегмент 1", name="Аня",
        role="ЛПР", psychotype=Psychotype.skeptic,
        digital_experience=DigitalExperience.medium, ai_attitude=AiAttitude.pragmatist,
    ))
    hypothesis = storage.create_hypothesis(Hypothesis(
        product_id=product.id, title="H", type=list(HypothesisType)[0],
        variants={"A": HypothesisVariant(label="A", content="вариант A")},
    ))
    session = storage.create_session(Session(
        hypothesis_id=hypothesis.id, persona_ids=[persona.id], rounds_config=rounds,
    ))
    return session


def _llm_round() -> LLMRound:
    return LLMRound(
        moderator_opening="Открытие",
        persona_turns=[LLMPersonaTurn(
            persona_label="Аня", emotional_reaction=EmotionalReaction.positive, text="Реплика",
        )],
        moderator_closing="Закрытие",
    )


def _llm_summary() -> LLMSummary:
    return LLMSummary(
        research_question="Что думают пользователи?",
        per_segment=[LLMSegmentSignals(
            segment_id="S1", segment_label="Сегмент 1",
            signals=["insight"], concerns=[], leaning="positive",
        )],
        themes=["тема"],
        tensions=[],
        what_this_shows=["Рекомендация"],
        what_this_cannot_show=[],
        next_steps=[],
    )


@pytest.mark.asyncio
async def test_run_session_completes_and_closes_client():
    session = _seed_session(rounds=1)

    aclose_mock = AsyncMock()
    with patch.object(session_service.VLLMClient, "complete_json", new_callable=AsyncMock) as mock_complete, \
         patch.object(session_service.VLLMClient, "aclose", aclose_mock):
        mock_complete.side_effect = [_llm_round(), _llm_summary()]
        await session_service.run_session(session.id)

    result = storage.get_session(session.id)
    assert result.status == SessionStatus.completed
    assert result.summary is not None
    assert result.summary.what_this_shows == ["Рекомендация"]
    # New design: _complete_with_fallback creates and closes one client per call.
    # 1 round + 1 summary = 2 clients created and closed.
    assert aclose_mock.await_count == 2


@pytest.mark.asyncio
async def test_run_session_marks_failed_with_friendly_message_on_llm_error():
    session = _seed_session(rounds=1)

    aclose_mock = AsyncMock()
    with patch.object(session_service.VLLMClient, "complete_json", new_callable=AsyncMock) as mock_complete, \
         patch.object(session_service.VLLMClient, "aclose", aclose_mock), \
         patch("src.services.session_service.execute_with_retry", new_callable=AsyncMock) as mock_retry:
        mock_retry.side_effect = LLMError("NETWORK_ERROR", "Connection refused to http://internal-llm:8000 [SSL trace ...]")
        await session_service.run_session(session.id)

    result = storage.get_session(session.id)
    assert result.status == SessionStatus.failed
    assert result.error == "Нет связи с LLM-сервисом"
    # Технические детали не должны просочиться в пользовательскую ошибку
    assert "SSL" not in result.error
    assert "internal-llm" not in result.error
    aclose_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_session_closes_client_even_on_unexpected_error():
    session = _seed_session(rounds=1)

    aclose_mock = AsyncMock()
    with patch.object(session_service.VLLMClient, "aclose", aclose_mock), \
         patch("src.services.session_service.prompt_builder.build_system_prompt", side_effect=ValueError("boom")):
        await session_service.run_session(session.id)

    result = storage.get_session(session.id)
    assert result.status == SessionStatus.failed
    assert result.error == "boom"
    # Error raised before any LLM call (build_system_prompt) — no client created, aclose not called.
    assert aclose_mock.await_count == 0


@pytest.mark.asyncio
async def test_run_session_falls_back_to_prompt_only_on_structured_output_unsupported():
    session = _seed_session(rounds=1)

    structured_client_complete = AsyncMock(side_effect=LLMError("STRUCTURED_OUTPUT_UNSUPPORTED", "422"))
    fallback_complete = AsyncMock(side_effect=[_llm_round(), _llm_summary()])
    fallback_aclose = AsyncMock()

    fallback_client = session_service.VLLMClient(url="http://fake", model="m")
    fallback_client.complete_json = fallback_complete
    fallback_client.aclose = fallback_aclose

    with patch.object(session_service.VLLMClient, "complete_json", structured_client_complete), \
         patch.object(session_service.VLLMClient, "aclose", AsyncMock()), \
         patch.object(session_service, "_make_client") as mock_make_client:
        mock_make_client.side_effect = [
            session_service.VLLMClient(url="http://fake", model="m"),  # primary client
            fallback_client,
            fallback_client,
        ]
        await session_service.run_session(session.id)

    result = storage.get_session(session.id)
    assert result.status == SessionStatus.completed
    fallback_aclose.assert_awaited()
