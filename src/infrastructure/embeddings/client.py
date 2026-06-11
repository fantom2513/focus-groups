"""Async embedding client (OpenAI-compatible /v1/embeddings)."""
import logging

import httpx

logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    pass


class EmbeddingClient:
    def __init__(
        self,
        url: str,
        model: str,
        api_key: str | None = None,
        timeout: int = 60,
        ssl_verify: bool = True,
    ):
        self.url = url.rstrip("/")
        self.model = model
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._http = httpx.AsyncClient(
            timeout=timeout,
            headers=headers,
            verify=ssl_verify,
            trust_env=False,
        )

    async def embed(self, text: str) -> list[float]:
        payload = {"model": self.model, "input": [text]}
        try:
            resp = await self._http.post(f"{self.url}/v1/embeddings", json=payload)
            resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise EmbeddingError(f"Embedding request timed out") from exc
        except httpx.RequestError as exc:
            raise EmbeddingError(f"Embedding network error: {exc}") from exc
        except httpx.HTTPStatusError as exc:
            raise EmbeddingError(f"Embedding HTTP {exc.response.status_code}: {exc.response.text[:200]}") from exc

        data = resp.json()
        return data["data"][0]["embedding"]

    async def aclose(self) -> None:
        await self._http.aclose()
