# System Architecture

This repository contains two cooperating applications:

- an inference server that exposes a small HTTP API in front of a local Ollama model
- a benchmark orchestrator that drives load against that API, adapts to rate limits, grades responses, and writes reports

The project is intentionally split so the server owns admission control and the client owns scheduling strategy. That separation is the main architectural choice in the repo: the server protects itself with hard limits, while the orchestrator tries to discover and exploit the safe operating region from the outside.

## High-level flow

At runtime, the data flow looks like this:

1. `inference-service` starts a FastAPI app and builds a request limiter plus an Ollama client.
2. `benchmark-orchestrator` loads `queue.jsonl`, expands each benchmark CSV into row-level tasks, and constructs an adaptive scheduler.
3. The scheduler sends `POST /infer` requests to the inference service.
4. The inference service either:
   - admits the request, calls Ollama, and returns a `200`
   - rejects immediately with `429 Too Many Requests` and `Retry-After`
   - returns `502` if the upstream Ollama call fails
5. The scheduler updates its control state from the observed responses, retries delayed tasks, and keeps the live Rich dashboard updated.
6. When all rows are resolved, the orchestrator writes a JSON report to `results/`.

## Repository layout

The main code lives under `src/`.

### `src/inference_service/`

This package owns the server-side API and admission control.

- [src/inference_service/main.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/main.py)
  CLI entrypoint for `inference-service`. Parses command-line overrides, loads settings, and launches Uvicorn.
- [src/inference_service/app.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/app.py)
  Application factory. Wires together settings, limiter, Ollama client, FastAPI routes, and lifespan cleanup.
- [src/inference_service/config.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/config.py)
  Environment-backed configuration model for host, port, model selection, request timeout, RPM, and concurrency.
- [src/inference_service/limiter.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/limiter.py)
  Core admission controller. Combines token-bucket RPM enforcement with a hard in-flight concurrency ceiling.
- [src/inference_service/ollama_client.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/ollama_client.py)
  Async HTTP wrapper around Ollama’s `/api/generate` endpoint.
- [src/inference_service/models.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/inference_service/models.py)
  Request and response schemas for the public HTTP API.

### `src/orchestrator/`

This package owns workload loading, adaptive scheduling, metrics, dashboard rendering, and reporting.

- [src/orchestrator/main.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/main.py)
  CLI entrypoint for `benchmark-orchestrator`. Loads queue/config, runs the scheduler, and persists final results.
- [src/orchestrator/config.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/config.py)
  Environment-backed settings for request timeout, controller tick, retry count, results path, and controller defaults.
- [src/orchestrator/queue_loader.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/queue_loader.py)
  Reads `queue.jsonl` and validates queue entries.
- [src/orchestrator/benchmark_loader.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/benchmark_loader.py)
  Expands a benchmark CSV into a list of `InferenceTask` objects.
- [src/orchestrator/task_models.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/task_models.py)
  Core data structures shared across modules: jobs, tasks, task state, and persisted task results.
- [src/orchestrator/inference_client.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/inference_client.py)
  HTTP client used by the scheduler to call the inference server.
- [src/orchestrator/retry_queue.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/retry_queue.py)
  Time-ordered heap for delayed retries.
- [src/orchestrator/scheduler.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/scheduler.py)
  Main control loop. Dispatches work, reacts to `429`s, tracks in-flight requests, schedules retries, and accumulates results.
- [src/orchestrator/metrics.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/metrics.py)
  Collects rolling statistics and produces immutable dashboard/report snapshots.
- [src/orchestrator/dashboard.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/dashboard.py)
  Rich terminal rendering for progress, throughput, controller state, latency, and response quality.
- [src/orchestrator/grader.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/grader.py)
  Minimal correctness heuristic used for benchmark scoring.
- [src/orchestrator/reporter.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/reporter.py)
  Writes the final run artifact as structured JSON.
- [src/orchestrator/test_mode.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/test_mode.py)
  Runs synthetic convergence scenarios against an in-process inference app and produces summary reports.

### Other top-level files

- [benchmark.csv](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/benchmark.csv)
  Example benchmark data source.
- [queue.jsonl](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/queue.jsonl)
  Example queue file that points benchmark jobs at CSV inputs.
- `tests/`
  Focused tests for the limiter, service API, queue loading, scheduler smoke behavior, metrics, grading, and convergence mode.

## Runtime boundaries

The key module boundaries are:

- Server boundary: `inference_service.app.create_app()` owns HTTP behavior and depends only on settings, the limiter, and the Ollama client.
- Client boundary: `orchestrator.inference_client.InferenceServiceClient` is the only module that knows how to speak to `/infer`.
- Scheduling boundary: `AdaptiveScheduler` owns orchestration policy but does not know about FastAPI or Ollama internals.
- Metrics boundary: `MetricsCollector` converts raw events into stable snapshots. The scheduler records events; the dashboard only renders snapshots.
- Reporting boundary: `reporter.write_results()` turns final task results and summary metrics into persisted artifacts.

Those boundaries are what make the repo extensible. For example:

- a new model backend could replace `OllamaClient` without changing the scheduler
- a new job source could replace `queue_loader` and `benchmark_loader` without changing dashboard logic
- a different control algorithm could replace `AdaptiveScheduler._adjust_controller()` without changing the inference API contract

## Why the architecture is shaped this way

There are a few deliberate choices behind the structure:

### 1. Server-side rejection instead of server-side queuing

The inference service rejects overload immediately with `429` rather than silently queueing requests. That keeps server behavior explicit and makes the benchmark honest: the client sees real pressure signals and must react to them.

### 2. Centralized retries

Retries are not delegated to worker tasks or the HTTP client. The scheduler owns retry timing through `RetryQueue`, which prevents uncontrolled retry storms and keeps backoff coordinated at the system level.

### 3. Separate pacing and concurrency control

The orchestrator controls two knobs:

- `target_concurrency`
- `launch_interval`

That split matters because some workloads are limited by RPM while others are limited by in-flight saturation. A single knob would be much harder to tune across both regimes.

### 4. Snapshot-based observability

Metrics are accumulated in one place and rendered elsewhere. That makes the dashboard easier to evolve without entangling UI code with scheduling logic.

## Main execution paths

### Inference service startup

1. `inference_service.main.main()` parses CLI flags.
2. `InferenceServiceSettings` loads `.env` values and applies CLI overrides.
3. `create_app()` builds:
   - `RequestAdmissionLimiter`
   - `OllamaClient`
   - FastAPI routes
4. Uvicorn serves the app.

### Benchmark run

1. `orchestrator.main.async_main()` loads settings and queue entries.
2. `expand_benchmark_job()` turns each CSV row into an `InferenceTask`.
3. `AdaptiveScheduler.run()` enters the control loop.
4. `_dispatch_ready_tasks()` launches work up to the current controller limits.
5. `_execute_task()` interprets `200`, `429`, and error responses.
6. `MetricsCollector` produces snapshots for the dashboard and final report.
7. `write_results()` persists the run summary and row-level results.

### Convergence test mode

1. `benchmark-test-mode` chooses a scenario pack.
2. `test_mode.run_scenario()` creates an in-process inference service with fixed synthetic latency.
3. The normal `AdaptiveScheduler` runs against that service.
4. Scenario checkpoints are converted into utilization curves and summary reports.

## Architectural trade-offs

The current design is intentionally pragmatic:

- The grading function is simple and fast, but not semantically rich.
- Reports are JSON-first; there is no database or long-lived control plane.
- The scheduler is single-process and event-loop driven, which is enough for the scale of this project.
- The controller is heuristic rather than model-based, which makes it understandable and easy to tune.

That trade-off fits the goal of the repository: demonstrate robust benchmark behavior under changing rate limits without overbuilding the surrounding infrastructure.
