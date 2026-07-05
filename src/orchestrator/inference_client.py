from __future__ import annotations

from dataclasses import dataclass

import httpx


@dataclass(slots=True)
class InferenceAttemptResult:
    status_code: int
    latency_ms: int | None = None
    answer: str | None = None
    retry_after_seconds: int | None = None
    error: str | None = None


class InferenceServiceClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            transport=transport,
        )

    async def infer(
        self,
        *,
        request_id: str,
        benchmark_run_id: str,
        row_id: str,
        question: str,
    ) -> InferenceAttemptResult:
        try:
            response = await self._client.post(
                "/infer",
                json={
                    "request_id": request_id,
                    "benchmark_run_id": benchmark_run_id,
                    "row_id": row_id,
                    "question": question,
                },
            )
        except httpx.HTTPError as exc:
            return InferenceAttemptResult(status_code=599, error=str(exc))

        if response.status_code == 200:
            payload = response.json()
            return InferenceAttemptResult(
                status_code=200,
                answer=payload["answer"],
                latency_ms=payload["latency_ms"],
            )

        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            return InferenceAttemptResult(
                status_code=429,
                retry_after_seconds=int(retry_after) if retry_after else 1,
                error="rate_limited",
            )

        return InferenceAttemptResult(
            status_code=response.status_code,
            error=response.text,
        )

    async def aclose(self) -> None:
        await self._client.aclose()
