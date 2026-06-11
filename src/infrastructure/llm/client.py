"""Async vLLM client (OpenAI-compatible /v1/chat/completions)."""
import html
import json
import logging
import re
from typing import Any, Literal, TypeVar, Type

import httpx
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

ResponseFormatMode = Literal["json_schema", "json_object", "none"]


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _strip_think_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _extract_json(raw: str) -> dict:
    """Извлекает первый полный JSON-объект из текста."""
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
    """Рекурсивно инлайнит $ref — большинство не-OpenAI LLM не резолвят их."""
    if isinstance(obj, dict):
        if "$ref" in obj:
            ref_name = obj["$ref"].split("/")[-1]
            return _inline_refs(defs[ref_name], defs)
        return {k: _inline_refs(v, defs) for k, v in obj.items() if k != "$defs"}
    if isinstance(obj, list):
        return [_inline_refs(item, defs) for item in obj]
    return obj


def _build_response_format(schema: Type[BaseModel]) -> dict:
    """json_schema — полная схема с именами полей."""
    raw_schema = schema.model_json_schema()
    defs = raw_schema.get("$defs", {})
    flat_schema = _inline_refs(raw_schema, defs)
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema.__name__,
            "strict": False,
            "schema": flat_schema,
        },
    }


def _build_response_format_simple() -> dict:
    """json_object — «верни JSON», без схемы. Промежуточный fallback для minimax и подобных."""
    return {"type": "json_object"}


class VLLMClient:
    """Async client for vLLM / OpenAI-compatible LLM endpoint."""

    def __init__(
        self,
        url: str,
        model: str,
        api_key: str | None = None,
        timeout: int = 180,
        temperature: float = 0.1,
        response_format_mode: ResponseFormatMode = "json_schema",
        ssl_verify: bool = True,
        seed: int | None = None,
    ):
        self.url = re.sub(r"/chat/completions$", "", url.rstrip("/"))
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.seed = seed
        self.response_format_mode = response_format_mode
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._headers = headers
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
        if self.seed is not None:
            payload["seed"] = self.seed
        if self.response_format_mode == "json_schema":
            payload["response_format"] = _build_response_format(schema)
        elif self.response_format_mode == "json_object":
            payload["response_format"] = _build_response_format_simple()
        # "none" — без response_format, модель вернёт текст

        logger.debug("LLM → %s  model=%s  mode=%s", self._endpoint, self.model, self.response_format_mode)
        try:
            resp = await self._http.post(self._endpoint, json=payload)
            resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise LLMError("TIMEOUT", f"LLM request timed out after {self.timeout}s") from exc
        except httpx.HTTPStatusError as exc:
            body = exc.response.text[:400]
            if exc.response.status_code == 422 and self.response_format_mode != "none":
                raise LLMError(
                    "STRUCTURED_OUTPUT_UNSUPPORTED",
                    f"Model rejected response_format (422): {body}",
                ) from exc
            raise LLMError("HTTP_ERROR", f"LLM HTTP {exc.response.status_code}: {body}") from exc
        except httpx.RequestError as exc:
            raise LLMError("NETWORK_ERROR", f"LLM network error: {exc}") from exc

        data = resp.json()
        message = data["choices"][0]["message"]
        content = message.get("content", "") or ""
        reasoning_content = message.get("reasoning_content", "") or ""

        # MiniMax M2.7 (and similar reasoning models on vLLM) sometimes return
        # an empty `content` but put the actual JSON inside `reasoning_content`.
        # Prefer `content` when it contains a JSON object; fall back to `reasoning_content`.
        if "{" in content:
            raw = content
        elif "{" in reasoning_content:
            logger.debug(
                "LLM content empty/no JSON, falling back to reasoning_content model=%s", self.model
            )
            raw = reasoning_content
        else:
            raw = content  # let _extract_json raise the appropriate error

        raw = _strip_think_tags(raw)
        parsed = _extract_json(raw)

        try:
            return schema.model_validate(parsed)
        except ValidationError as exc:
            # A1: логируем сырой ответ — без этого диагностика вслепую
            logger.error(
                "SCHEMA_MISMATCH model=%s mode=%s schema=%s\nparsed=%r\n"
                "content=%r\nreasoning_content=%r\nerror=%s",
                self.model, self.response_format_mode, schema.__name__, parsed,
                content, reasoning_content, exc,
            )
            raise LLMError("SCHEMA_MISMATCH", f"LLM output doesn't match schema: {exc}") from exc
