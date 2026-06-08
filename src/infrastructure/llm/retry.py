"""Async retry with exponential backoff for LLM calls."""
import asyncio
import logging
import random
from typing import Awaitable, Callable, TypeVar

from .client import LLMError

logger = logging.getLogger(__name__)

T = TypeVar("T")

# HTTP_ERROR не ретраим — сервер вернул осмысленный отказ (401/422/502)
# TIMEOUT ретраим с увеличенной задержкой — временная перегрузка LLM, повтор через время имеет смысл
_RETRYABLE_CODES = {"INVALID_JSON", "SCHEMA_MISMATCH", "NETWORK_ERROR", "TIMEOUT"}
_TIMEOUT_BASE_DELAY = 5.0  # секунд, больше чем base_delay для нетаймаутных ошибок


async def execute_with_retry(
    fn: Callable[[], Awaitable[T]],
    max_attempts: int = 3,
    base_delay: float = 1.0,
) -> T:
    """Call async fn up to max_attempts times. Retries on retryable LLMError."""
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await fn()
        except LLMError as exc:
            last_exc = exc
            if exc.code not in _RETRYABLE_CODES or attempt == max_attempts:
                raise
            effective_base = _TIMEOUT_BASE_DELAY if exc.code == "TIMEOUT" else base_delay
            delay = effective_base * (2 ** (attempt - 1)) + random.uniform(0, 0.5)
            logger.warning("LLM attempt %d/%d failed (%s), retry in %.1fs", attempt, max_attempts, exc.code, delay)
            await asyncio.sleep(delay)
    raise last_exc  # type: ignore[misc]
