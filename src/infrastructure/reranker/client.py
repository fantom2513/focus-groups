"""Async reranker client (OpenAI-compatible /v1/rerank)."""
import logging

import httpx

logger = logging.getLogger(__name__)


class RerankerError(Exception):
    pass


class RerankerClient:
    def __init__(
        self,
        url: str,
        model: str,
        api_key: str | None = None,
        timeout: int = 30,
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

    async def rerank(self, query: str, documents: list[str]) -> list[tuple[int, float]]:
        """Returns list of (original_index, relevance_score) sorted by score desc."""
        if not documents:
            return []
        payload = {"model": self.model, "query": query, "documents": documents}
        try:
            resp = await self._http.post(f"{self.url}/v1/rerank", json=payload)
            resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise RerankerError(f"Reranker request timed out") from exc
        except httpx.RequestError as exc:
            raise RerankerError(f"Reranker network error: {exc}") from exc
        except httpx.HTTPStatusError as exc:
            raise RerankerError(f"Reranker HTTP {exc.response.status_code}: {exc.response.text[:200]}") from exc

        data = resp.json()
        results = data.get("results", [])
        ranked = [(item["index"], item["relevance_score"]) for item in results]
        ranked.sort(key=lambda x: -x[1])
        return ranked

    async def aclose(self) -> None:
        await self._http.aclose()
