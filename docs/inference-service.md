# Inference Service

The inference service is a thin FastAPI wrapper around a local Ollama model. Its job is not to maximize raw model throughput on its own. Its job is to present a stable, explicit contract to external clients:

- accept requests up to a configured RPM limit
- accept requests up to a configured in-flight concurrency limit
- reject excess work immediately with `429`
- return short model answers with measured latency when requests are admitted

This design makes the service predictable and makes it possible to benchmark client-side scheduling behavior honestly.

## Responsibilities

The service owns four concerns:

1. Configuration loading
2. HTTP API surface
3. Admission control
4. Upstream Ollama invocation

Everything else, including retry strategy and queue management, is intentionally left to the orchestrator.

## Public API

The app exposes two routes from [src/inference_service/app.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/app.py).

### `GET /healthz`

Returns a simple health payload:

- `status`
- `model`
- `max_rpm`
- `max_concurrency`
- `inflight`

This endpoint is mainly for smoke checks and for confirming which server configuration is currently active.

### `POST /infer`

Accepts an [InferenceRequest](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/models.py) payload:

- `request_id`
- `benchmark_run_id`
- `row_id`
- `question`

Possible outcomes:

- `200 OK`
  The request was admitted and Ollama returned a response.
- `429 Too Many Requests`
  The service rejected the request because either the token bucket or the in-flight cap was exhausted. A `Retry-After` header is included.
- `502 Bad Gateway`
  The request was admitted, but the upstream Ollama call failed.

## Module breakdown

### [src/inference_service/main.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/main.py)

This is the CLI entrypoint behind `inference-service`.

It does three things:

1. parse optional CLI overrides such as `--max-rpm` and `--max-concurrency`
2. instantiate `InferenceServiceSettings`
3. launch Uvicorn with the FastAPI app

The file is intentionally small. It keeps boot logic separate from request handling logic.

### [src/inference_service/config.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/config.py)

`InferenceServiceSettings` is a Pydantic settings model backed by `.env`.

Important fields:

- `OLLAMA_MODEL`
- `OLLAMA_BASE_URL`
- `OLLAMA_TIMEOUT_SECONDS`
- `SERVICE_HOST`
- `SERVICE_PORT`
- `SERVICE_MAX_RPM`
- `SERVICE_MAX_CONCURRENCY`

This gives the service two configuration channels:

- `.env` for stable defaults
- CLI flags for ad hoc experiments

### [src/inference_service/models.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/models.py)

This file defines the external API schema:

- `InferenceRequest`
- `InferenceResponse`
- `ErrorResponse`

Keeping these models isolated makes the API contract explicit and testable.

### [src/inference_service/ollama_client.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/ollama_client.py)

`OllamaClient` is a small async wrapper around Ollama’s `/api/generate` endpoint.

Important behavior:

- trims the configured base URL once at construction time
- sends a deterministic prompt with `temperature = 0`
- disables Ollama streaming
- strips the returned text before exposing it to the rest of the app

The service does not expose Ollama-specific payloads directly. It normalizes them into its own response schema.

### [src/inference_service/limiter.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/limiter.py)

This is the most important server-side module.

`RequestAdmissionLimiter` combines:

- a token bucket for requests-per-minute
- a hard limit on concurrent in-flight requests

Key implementation details:

- Tokens start full, so the service can burst at startup.
- Token refill is continuous based on elapsed monotonic time.
- Admission is protected by an `asyncio.Lock` so inflight and token state stay consistent under concurrency.
- Concurrency rejection returns a simple `retry_after_seconds = 1`.
- RPM rejection computes a wait time from the missing fraction of the next token.

This module does not queue. That is deliberate. Queueing would blur the distinction between accepted and rejected work and would hide useful pressure feedback from the client.

## Request lifecycle

The `/infer` path in [src/inference_service/app.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/app.py) follows this sequence:

1. Deserialize the JSON body into `InferenceRequest`.
2. Ask `RequestAdmissionLimiter.try_acquire()` whether the request may proceed.
3. If admission fails:
   - return `429`
   - include `Retry-After`
   - do not call Ollama
4. If admission succeeds:
   - measure start time
   - call `OllamaClient.generate_answer()`
   - release the limiter in a `finally` block
5. If Ollama errors:
   - return `502`
6. Otherwise:
   - compute `latency_ms`
   - return `InferenceResponse`

The `finally` block around `limiter.release()` is an important detail. It ensures in-flight counters are decremented even if the upstream request fails.

## Why the service does not retry

The service never retries upstream model calls and never retries client requests internally.

That choice keeps responsibilities clean:

- the service decides whether work is admissible
- the orchestrator decides when and whether to retry

In a benchmark setting this is especially useful, because it keeps client behavior visible rather than burying it inside server internals.

## Operational behavior

The service’s observable behavior comes from two independent ceilings:

### RPM ceiling

The token bucket limits the long-run rate to:

`SERVICE_MAX_RPM / 60`

Because the bucket starts full, short runs can exceed that steady-state rate temporarily.

### Concurrency ceiling

The in-flight cap limits simultaneous admitted requests to:

`SERVICE_MAX_CONCURRENCY`

If the model latency is high, this ceiling can dominate effective throughput even when the RPM budget is generous.

### Combined effect

The true steady-state throughput ceiling is:

`min(SERVICE_MAX_RPM / 60, SERVICE_MAX_CONCURRENCY / average_latency_seconds)`

That combined ceiling is exactly what the orchestrator is trying to discover from the outside.

## Interaction with the orchestrator

The orchestrator depends on three aspects of the service contract:

1. `429` is immediate and meaningful
2. `Retry-After` gives a lower bound on when a retry is worth attempting
3. `latency_ms` gives a signal about how much useful work the admitted requests are doing

Because the service is strict and explicit, the orchestrator can build a practical adaptive controller without needing private knowledge of the server’s configuration.

## Testing coverage

The service behavior is primarily exercised by:

- [tests/test_inference_service.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/tests/test_inference_service.py)
  API-level behavior and response handling
- [tests/test_limiter.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/tests/test_limiter.py)
  limiter-specific correctness

Those tests cover the contract that matters most for the rest of the system: admission, rejection, and clean response semantics.
