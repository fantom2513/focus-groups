"""Async vLLM client (OpenAI-compatible /v1/chat/completions)."""
import html
import json
import logging
import re
from typing import Any, TypeVar, Type

import httpx
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _strip_think_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _extract_json(raw: str) -> dict:
    """Извлекает первый полный JSON-объект из текста.

    Использует JSONDecoder.raw_decode вместо greedy-regex, чтобы не захватывать
    текст после закрывающей скобки.
    """
    raw = re.sub(r"```json\s*", "", raw)
    raw = re.sub(r"```\s*", "", raw)
    raw = html.unescape(raw).strip()

    start = raw.find("{")
    if start == -1:
        raise LLMError("INVALID_JSON", f"No JSON object found in LLM response: {raw[:200]!r}")
    try:
        obj, _ = json.JSONDecoder().raw_decode(raw, start)
        return obj
    except json.JSONDecodeError as exc:
        raise LLMError("INVALID_JSON", f"JSON parse error: {exc}") from exc


def _inline_refs(obj: Any, defs: dict) -> Any:
    """Рекурсивно инлайнит $ref в JSON Schema.

    Pydantic генерирует $defs + $ref для вложенных моделей. Большинство
    LLM-API (не OpenAI) не резолвят $ref и нужен плоский JSON Schema.
    """
    if isinstance(obj, dict):
        if "$ref" in obj:
            ref_name = obj["$ref"].split("/")[-1]
            return _inline_refs(defs[ref_name], defs)
        return {k: _inline_refs(v, defs) for k, v in obj.items() if k != "$defs"}
    if isinstance(obj, list):
        return [_inline_refs(item, defs) for item in obj]
    return obj


def _build_response_format(schema: Type[BaseModel]) -> dict:
    raw_schema = schema.model_json_schema()
    defs = raw_schema.get("$defs", {})
    flat_schema = _inline_refs(raw_schema, defs)
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema.__name__,
            "strict": False,  # True ломается с anyOf/nullable-полями
            "schema": flat_schema,
        },
    }


class VLLMClient:
    """Async client for vLLM / OpenAI-compatible LLM endpoint."""

    def __init__(
        self,
        url: str,
        model: str,
        api_key: str | None = None,
        timeout: int = 180,
        temperature: float = 0.1,
        structured_output: bool = True,
        ssl_verify: bool = True,
    ):
        # Убираем /chat/completions если вдруг передали — добавим сами в endpoint
        self.url = re.sub(r"/chat/completions$", "", url.rstrip("/"))
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.structured_output = structured_output
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._headers = headers
        # trust_env=False — обходим корпоративный прокси (как в bulk_summary_test.py)
        self._http = httpx.AsyncClient(
            timeout=self.timeout,
            headers=self._headers,
            verify=ssl_verify,
            trust_env=False,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def _endpoint(self) -> str:
        return f"{self.url}/chat/completions"

    async def complete_json(self, prompt: str, schema: Type[T], system: str | None = None) -> T:
        """Send prompt, expect JSON matching schema. Raises LLMError on failure.

        `system`, если передан, отправляется отдельным system-сообщением перед
        user-сообщением (нужно для оркестрации фокус-групп — system-промпт
        задаёт продукт+персон один раз на всю сессию, user-промпт меняется по раундам).
        """
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "stream": False,
        }
        if self.structured_output:
            payload["response_format"] = _build_response_format(schema)

        logger.debug("LLM → %s  model=%s  structured=%s", self._endpoint, self.model, self.structured_output)
        try:
            resp = await self._http.post(self._endpoint, json=payload)
            resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise LLMError("TIMEOUT", f"LLM request timed out after {self.timeout}s") from exc
        except httpx.HTTPStatusError as exc:
            body = exc.response.text[:400]
            if exc.response.status_code == 422 and self.structured_output:
                raise LLMError(
                    "STRUCTURED_OUTPUT_UNSUPPORTED",
                    f"Model rejected structured_output (422): {body}",
                ) from exc
            raise LLMError("HTTP_ERROR", f"LLM HTTP {exc.response.status_code}: {body}") from exc
        except httpx.RequestError as exc:
            raise LLMError("NETWORK_ERROR", f"LLM network error: {exc}") from exc

        data = resp.json()
        raw: str = data["choices"][0]["message"]["content"]
        raw = _strip_think_tags(raw)
        parsed = _extract_json(raw)

        try:
            return schema.model_validate(parsed)
        except ValidationError as exc:
            raise LLMError("SCHEMA_MISMATCH", f"LLM output doesn't match schema: {exc}") from exc
