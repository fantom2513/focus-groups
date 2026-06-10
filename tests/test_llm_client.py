"""Unit-тесты для VLLMClient и вспомогательных функций (перенос паттерна из umux-api)."""
import pytest
import httpx
from unittest.mock import AsyncMock, patch
from pydantic import BaseModel

from src.infrastructure.llm.client import VLLMClient, LLMError, _strip_think_tags, _extract_json, _inline_refs
from src.infrastructure.llm.retry import execute_with_retry


# ---------------------------------------------------------------------------
# _strip_think_tags / _extract_json / _inline_refs — перенесённая логика
# ---------------------------------------------------------------------------

def test_strip_think_tags_removes_block():
    raw = "<think>внутреннее рассуждение</think>{"
    assert _strip_think_tags(raw) == "{"


def test_extract_json_plain():
    assert _extract_json('{"key": "val"}') == {"key": "val"}


def test_extract_json_with_fence():
    raw = '```json\n{"key": "val"}\n```'
    assert _extract_json(raw) == {"key": "val"}


def test_extract_json_no_json_raises():
    with pytest.raises(LLMError) as exc_info:
        _extract_json("просто текст без json")
    assert exc_info.value.code == "INVALID_JSON"


def test_inline_refs_resolves_ref():
    defs = {"Nested": {"type": "object", "properties": {"x": {"type": "string"}}}}
    schema = {"items": {"$ref": "#/$defs/Nested"}}
    result = _inline_refs(schema, defs)
    assert result == {"items": {"type": "object", "properties": {"x": {"type": "string"}}}}


# ---------------------------------------------------------------------------
# VLLMClient.complete_json
# ---------------------------------------------------------------------------

class _SimpleSchema(BaseModel):
    value: str


def _make_response(content: str) -> httpx.Response:
    body = {"choices": [{"message": {"content": content}}]}
    resp = httpx.Response(200, json=body)
    resp.request = httpx.Request("POST", "http://fake/v1/chat/completions")
    return resp


@pytest.mark.asyncio
async def test_complete_json_success():
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")
    payload = '{"value": "hello"}'

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response(payload)
        result = await client.complete_json("prompt", _SimpleSchema)

    assert result.value == "hello"


@pytest.mark.asyncio
async def test_complete_json_strips_think_tags():
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")
    payload = '<think>думаю...</think>{"value": "ok"}'

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response(payload)
        result = await client.complete_json("prompt", _SimpleSchema)

    assert result.value == "ok"


@pytest.mark.asyncio
async def test_complete_json_schema_mismatch_raises():
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")
    payload = '{"wrong_field": 123}'

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response(payload)
        with pytest.raises(LLMError) as exc_info:
            await client.complete_json("prompt", _SimpleSchema)

    assert exc_info.value.code == "SCHEMA_MISMATCH"


@pytest.mark.asyncio
async def test_complete_json_timeout_raises():
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model", timeout=1)

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.side_effect = httpx.TimeoutException("timed out")
        with pytest.raises(LLMError) as exc_info:
            await client.complete_json("prompt", _SimpleSchema)

    assert exc_info.value.code == "TIMEOUT"


# ---------------------------------------------------------------------------
# Адаптация для focus-groups: опциональный system-message
# (прототип использует раздельные system_prompt/user_prompt — в отличие от umux,
# где complete_json шлёт только один user-message)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_complete_json_includes_system_message_when_provided():
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response('{"value": "ok"}')
        await client.complete_json("user prompt", _SimpleSchema, system="system prompt")

    sent_payload = mock_post.call_args.kwargs["json"]
    assert sent_payload["messages"] == [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "user prompt"},
    ]


@pytest.mark.asyncio
async def test_complete_json_omits_system_message_when_not_provided():
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response('{"value": "ok"}')
        await client.complete_json("user prompt", _SimpleSchema)

    sent_payload = mock_post.call_args.kwargs["json"]
    assert sent_payload["messages"] == [{"role": "user", "content": "user prompt"}]


# ---------------------------------------------------------------------------
# execute_with_retry
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_retry_succeeds_on_second_attempt():
    calls = 0

    async def flaky():
        nonlocal calls
        calls += 1
        if calls < 2:
            raise LLMError("INVALID_JSON", "bad json")
        return "ok"

    result = await execute_with_retry(flaky, max_attempts=3, base_delay=0.0)
    assert result == "ok"
    assert calls == 2


@pytest.mark.asyncio
async def test_retry_raises_after_max_attempts():
    async def always_fail():
        raise LLMError("INVALID_JSON", "bad json")

    with pytest.raises(LLMError):
        await execute_with_retry(always_fail, max_attempts=2, base_delay=0.0)


@pytest.mark.asyncio
async def test_retry_does_not_retry_http_error():
    calls = 0

    async def fail_http():
        nonlocal calls
        calls += 1
        raise LLMError("HTTP_ERROR", "404")

    with pytest.raises(LLMError):
        await execute_with_retry(fail_http, max_attempts=3, base_delay=0.0)

    assert calls == 1  # не ретраим HTTP_ERROR


@pytest.mark.asyncio
async def test_retry_retries_on_timeout():
    calls = 0

    async def fail_timeout():
        nonlocal calls
        calls += 1
        raise LLMError("TIMEOUT", "timed out")

    with pytest.raises(LLMError) as exc_info:
        await execute_with_retry(fail_timeout, max_attempts=3, base_delay=0.0)

    assert calls == 3
    assert exc_info.value.code == "TIMEOUT"


# ---------------------------------------------------------------------------
# reasoning_content fallback (MiniMax M2.7 — content empty, JSON in reasoning_content)
# ---------------------------------------------------------------------------

def _make_response_with_reasoning(content: str, reasoning_content: str) -> httpx.Response:
    body = {"choices": [{"message": {"content": content, "reasoning_content": reasoning_content}}]}
    resp = httpx.Response(200, json=body)
    resp.request = httpx.Request("POST", "http://fake/v1/chat/completions")
    return resp


@pytest.mark.asyncio
async def test_complete_json_uses_reasoning_content_when_content_empty():
    """When content is empty but reasoning_content holds valid JSON, result must be returned correctly."""
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response_with_reasoning(
            content="",
            reasoning_content='{"value": "from_reasoning"}',
        )
        result = await client.complete_json("prompt", _SimpleSchema)

    assert result.value == "from_reasoning"


@pytest.mark.asyncio
async def test_complete_json_prefers_content_when_both_have_json():
    """When both content and reasoning_content contain JSON, content wins."""
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response_with_reasoning(
            content='{"value": "from_content"}',
            reasoning_content='{"value": "from_reasoning"}',
        )
        result = await client.complete_json("prompt", _SimpleSchema)

    assert result.value == "from_content"


@pytest.mark.asyncio
async def test_complete_json_schema_mismatch_logs_both_fields(caplog):
    """On SCHEMA_MISMATCH both content and reasoning_content are logged for diagnostics."""
    import logging
    client = VLLMClient(url="http://fake/v1/chat/completions", model="test-model")

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = _make_response_with_reasoning(
            content='{"wrong_field": 123}',
            reasoning_content="some reasoning text",
        )
        with caplog.at_level(logging.ERROR, logger="src.infrastructure.llm.client"):
            with pytest.raises(LLMError) as exc_info:
                await client.complete_json("prompt", _SimpleSchema)

    assert exc_info.value.code == "SCHEMA_MISMATCH"
    log_text = caplog.text
    assert "reasoning_content" in log_text
