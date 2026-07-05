from __future__ import annotations

import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from inference_service.config import InferenceServiceSettings
from inference_service.limiter import RequestAdmissionLimiter
from inference_service.models import ErrorResponse, InferenceRequest, InferenceResponse
from inference_service.ollama_client import OllamaClient


def create_app(
    settings: InferenceServiceSettings | None = None,
    *,
    limiter: RequestAdmissionLimiter | None = None,
    ollama_client: OllamaClient | None = None,
) -> FastAPI:
    settings = settings or InferenceServiceSettings()
    limiter = limiter or RequestAdmissionLimiter(
        max_requests_per_minute=settings.service_max_rpm,
        max_concurrent_inflight=settings.service_max_concurrency,
    )
    client = ollama_client or OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.ollama_timeout_seconds,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            await client.aclose()

    app = FastAPI(title="Rate-Limited Inference Service", lifespan=lifespan)
    app.state.settings = settings
    app.state.limiter = limiter
    app.state.ollama_client = client

    @app.get("/healthz")
    async def healthcheck() -> dict[str, object]:
        return {
            "status": "ok",
            "model": settings.ollama_model,
            "max_rpm": settings.service_max_rpm,
            "max_concurrency": settings.service_max_concurrency,
            "inflight": limiter.inflight,
        }

    @app.post(
        "/infer",
        response_model=InferenceResponse,
        responses={429: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    )
    async def infer(payload: InferenceRequest) -> InferenceResponse | JSONResponse:
        admission = await limiter.try_acquire()
        if not admission.admitted:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(admission.retry_after_seconds or 1)},
                content=ErrorResponse(error="rate_limited").model_dump(),
            )

        started_at = time.perf_counter()
        try:
            answer = await client.generate_answer(payload.question)
        except httpx.HTTPError:
            return JSONResponse(
                status_code=502,
                content=ErrorResponse(error="upstream_error").model_dump(),
            )
        finally:
            await limiter.release()

        latency_ms = int((time.perf_counter() - started_at) * 1000)
        return InferenceResponse(
            request_id=payload.request_id,
            benchmark_run_id=payload.benchmark_run_id,
            row_id=payload.row_id,
            answer=answer,
            model=settings.ollama_model,
            latency_ms=latency_ms,
        )

    return app
