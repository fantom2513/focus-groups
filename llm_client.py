"""
Клиент Ollama. Использует OpenAI-совместимый /api/chat с JSON structured output.
"""
from __future__ import annotations

import re
import json
from enum import Enum
from typing import Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from config import settings

T = TypeVar("T", bound=BaseModel)


class LLMErrorCode(str, Enum):
    TIMEOUT       = "TIMEOUT"
    HTTP_ERROR    = "HTTP_ERROR"
    NETWORK_ERROR = "NETWORK_ERROR"
    INVALID_JSON  = "INVALID_JSON"


class LLMError(Exception):
    def __init__(self, code: LLMErrorCode, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


def _extract_json(text: str) -> str:
    """Срезает markdown-обёртку ```json ... ``` если она есть."""
    match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
    if match:
        return match.group(1)
    # Ищем первый '{' — может быть ведущий текст от модели
    idx = text.find("{")
    if idx != -1:
        return text[idx:]
    return text


def complete_json(
    system_prompt: str,
    user_prompt: str,
    schema: Type[T],
) -> T:
    """
    Отправляет запрос в Ollama с format=json_schema и возвращает
    валидированный Pydantic-объект типа schema.

    Fallback: если structured output не дал валидный объект —
    пробуем распарсить JSON из текста ответа.
    """
    json_schema = schema.model_json_schema()

    payload = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
        "stream": False,
        "options": {"temperature": settings.ollama_temperature},
        "format": json_schema,
    }

    try:
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(
                f"{settings.ollama_url}/api/chat",
                json=payload,
            )
    except httpx.TimeoutException as e:
        raise LLMError(LLMErrorCode.TIMEOUT, str(e))
    except httpx.NetworkError as e:
        raise LLMError(LLMErrorCode.NETWORK_ERROR, str(e))

    if resp.status_code != 200:
        raise LLMError(
            LLMErrorCode.HTTP_ERROR,
            f"HTTP {resp.status_code}: {resp.text[:300]}",
        )

    try:
        data = resp.json()
        content: str = data["message"]["content"]
    except (KeyError, ValueError) as e:
        raise LLMError(LLMErrorCode.INVALID_JSON, f"Неожиданный формат ответа: {e}")

    # Попытка 1: прямая валидация (structured output сработал)
    try:
        result = schema.model_validate_json(content)
        print(f"[LLM OK] {schema.__name__} | raw={content[:200]!r}")
        return result
    except (ValidationError, ValueError) as e1:
        print(f"[LLM] direct validate failed ({e1}), trying fallback")

    # Попытка 2: fallback — срезаем markdown и ищем JSON в тексте
    try:
        cleaned = _extract_json(content)
        obj = json.loads(cleaned)
        result = schema.model_validate(obj)
        print(f"[LLM fallback OK] {schema.__name__} | cleaned={cleaned[:200]!r}")
        return result
    except (json.JSONDecodeError, ValidationError, ValueError) as e:
        print(f"[LLM FAIL] {schema.__name__} | error={e} | raw={content[:500]!r}")
        raise LLMError(
            LLMErrorCode.INVALID_JSON,
            f"Не удалось распарсить ответ модели: {e}\n\nОтвет:\n{content[:500]}",
        )
