# Benchmark Live Inference Server

This repository contains a rate-limited inference service and an adaptive benchmark orchestrator.

## Milestone 1: inference service

The service is a FastAPI wrapper around a local Ollama model that:

- enforces a maximum requests-per-minute budget
- enforces a maximum number of concurrent in-flight requests
- rejects excess load immediately with HTTP `429` and a `Retry-After` header
- does not queue requests internally

## Setup

Preferred:

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip install -e ".[dev]"
cp .env.example .env
```

Fallback:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Pull a small Ollama model before starting the service:

```bash
ollama pull qwen2.5:0.5b
```

## Run the inference service

```bash
inference-service
```

Or override limits at startup:

```bash
inference-service --max-rpm 30 --max-concurrency 2 --port 8001
```

## API

Health check:

```bash
curl http://localhost:8000/healthz
```

Inference request:

```bash
curl -X POST http://localhost:8000/infer \
  -H 'content-type: application/json' \
  -d '{
    "request_id": "req-1",
    "benchmark_run_id": "run-001",
    "row_id": "42",
    "question": "What is the capital of France?"
  }'
```

## Tests

```bash
pytest
```

## Run the orchestrator

Start the inference service first, then run:

```bash
benchmark-orchestrator --queue queue.jsonl
```

The orchestrator will:

- read queue entries from `queue.jsonl`
- expand each benchmark CSV into row-level tasks
- adapt concurrency and launch pacing from observed `200` and `429` responses
- print a live terminal dashboard with progress, throughput, controller state, latency, retries, and ETA
- write a structured JSON report to `results/`

Technical documentation:

- [System Architecture](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/docs/system-architecture.md)
- [Inference Service](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/docs/inference-service.md)
- [Benchmark Controller Logic](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/docs/benchmark-controller.md)
- [CLI Metrics](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/docs/cli-metrics.md)

## Run convergence test mode

This mode runs three fixed inference-service profiles against the orchestrator and compares observed throughput to the theoretical ceiling over the first `100` completions.

```bash
benchmark-test-mode
```

Optional overrides:

```bash
benchmark-test-mode --samples 100 --step 10 --results-dir results
```

Run the broader edge-case pack:

```bash
benchmark-test-mode --profile extended
```

It writes both JSON and Markdown reports to `results/` and prints a compact terminal summary showing:

- theoretical throughput ceiling
- observed throughput at each checkpoint
- utilization ratio versus the ceiling
- time to reach 90% of the theoretical limit
