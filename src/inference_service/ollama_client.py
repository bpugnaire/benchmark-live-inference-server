from __future__ import annotations

import httpx


class OllamaClient:
    def __init__(self, *, base_url: str, model: str, timeout_seconds: float) -> None:
        self._model = model
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
        )

    @property
    def model(self) -> str:
        return self._model

    async def generate_answer(self, question: str) -> str:
        prompt = (
            "Answer the following question in 1 word or as briefly as possible.\n\n"
            f"Question: {question}\n"
            "Answer:"
        )

        response = await self._client.post(
            "/api/generate",
            json={
                "model": self._model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0,
                },
            },
        )
        response.raise_for_status()
        payload = response.json()
        answer = (payload.get("response") or "").strip()
        return answer

    async def aclose(self) -> None:
        await self._client.aclose()
