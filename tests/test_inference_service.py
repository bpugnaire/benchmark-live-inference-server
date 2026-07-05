import asyncio

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from inference_service.app import create_app
from inference_service.config import InferenceServiceSettings


class FakeOllamaClient:
    def __init__(self, *, delay_seconds: float = 0.0) -> None:
        self.delay_seconds = delay_seconds
        self.closed = False

    async def generate_answer(self, question: str) -> str:
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        return f"answer:{question}"

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_infer_returns_answer_payload() -> None:
    settings = InferenceServiceSettings(
        SERVICE_MAX_RPM=60,
        SERVICE_MAX_CONCURRENCY=2,
    )
    app = create_app(settings, ollama_client=FakeOllamaClient())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        response = await client.post(
            "/infer",
            json={
                "request_id": "req-1",
                "benchmark_run_id": "run-1",
                "row_id": "1",
                "question": "What is the capital of France?",
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["request_id"] == "req-1"
    assert payload["answer"] == "answer:What is the capital of France?"
    assert payload["model"] == settings.ollama_model
    assert payload["latency_ms"] >= 0


@pytest.mark.asyncio
async def test_returns_429_without_queueing_when_concurrency_is_exceeded() -> None:
    settings = InferenceServiceSettings(
        SERVICE_MAX_RPM=60,
        SERVICE_MAX_CONCURRENCY=1,
    )
    app = create_app(settings, ollama_client=FakeOllamaClient(delay_seconds=0.1))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        first = asyncio.create_task(
            client.post(
                "/infer",
                json={
                    "request_id": "req-1",
                    "benchmark_run_id": "run-1",
                    "row_id": "1",
                    "question": "first",
                },
            )
        )
        await asyncio.sleep(0.01)
        second = await client.post(
            "/infer",
            json={
                "request_id": "req-2",
                "benchmark_run_id": "run-1",
                "row_id": "2",
                "question": "second",
            },
        )
        first_response = await first

    assert first_response.status_code == 200
    assert second.status_code == 429
    assert second.headers["Retry-After"] == "1"
    assert second.json() == {"error": "rate_limited"}


@pytest.mark.asyncio
async def test_returns_502_for_upstream_http_errors() -> None:
    class FailingClient:
        async def generate_answer(self, question: str) -> str:
            raise httpx.ReadTimeout("timed out")

        async def aclose(self) -> None:
            return None

    app = create_app(InferenceServiceSettings(), ollama_client=FailingClient())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        response = await client.post(
            "/infer",
            json={
                "request_id": "req-1",
                "benchmark_run_id": "run-1",
                "row_id": "1",
                "question": "hello",
            },
        )

    assert response.status_code == 502
    assert response.json() == {"error": "upstream_error"}
