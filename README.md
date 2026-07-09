# Benchmark Live Inference Server

Rate-limited inference service and adaptive benchmark orchestrator for evaluating how well a client saturates a constrained model endpoint without melting it.

This repository contains two CLI entrypoints:

- `inference-service`: a FastAPI wrapper around a local Ollama model with explicit RPM and concurrency admission control
- `benchmark-orchestrator`: an adaptive load driver that reads a queue file, retries intelligently, and converges toward the service limit

## Quickstart

Tested on standard macOS/Linux developer environments.

Prerequisites:

- Python `3.11`
- [Ollama](https://ollama.com/) installed locally

Install dependencies, create the local config file, and pull the default model:

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip install -e .
cp .env.example .env
ollama pull qwen2.5:0.5b
```

Start the inference service:

```bash
inference-service
```

Run the benchmark orchestrator against the example queue file:

```bash
benchmark-orchestrator --queue queue.jsonl
```

## Installation

The project assumes:

- Python `3.11`
- Ollama is installed and running locally
- a local model has been pulled, for example:

```bash
ollama pull qwen2.5:0.5b
```

If you want to use a different model, update `.env` or set `OLLAMA_MODEL` accordingly.


Preferred install path with `uv`:

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip install -e .
cp .env.example .env
```

## Commands

### Start the inference service

Required command:

```bash
inference-service
```

Example with explicit limit overrides:

```bash
inference-service --max-rpm 30 --max-concurrency 2 --port 8001
```

Optional health check:

```bash
curl -s http://localhost:8000/healthz
```

### Run the benchmark orchestrator

Required command:

```bash
benchmark-orchestrator --queue queue.jsonl
```

The orchestrator will:

- read queue entries from `queue.jsonl`
- expand each benchmark CSV into row-level tasks
- adapt concurrency and launch pacing from observed `200` and `429` responses
- display a live terminal dashboard with progress, throughput, controller state, retries, latency, and ETA
- write a structured JSON report to `results/`

### Run convergence test mode

Optional benchmarking harness for validating controller convergence against synthetic service profiles. By default it runs 3 representative scenarios:

- `rpm-bound`
- `balanced`
- `concurrency-bound`

The extended profile runs 8 total scenarios, adding lower-RPM and slower-latency edge cases to stress the controller more aggressively.

```bash
benchmark-test-mode
```

Useful variants:

```bash
benchmark-test-mode --samples 100 --step 10 --results-dir results
benchmark-test-mode --profile extended
```

This writes both JSON and Markdown reports to `results/`.

## Repository Layout

The main code lives in `src/`:

- `src/inference_service/`: FastAPI app, limiter, Ollama client, request/response models, service config
- `src/orchestrator/`: queue loading, scheduler, retry queue, metrics, dashboard, reporting, convergence test mode

Main data files:

- `queue.jsonl`: queue of benchmark jobs
- `benchmark.csv`: example benchmark input

Tests live under `tests/`.

## Design Note

### Built

A small inference service with explicit RPM and concurrency admission control, plus a separate benchmark orchestrator that adapts concurrency, launch pacing, and retries from observed `200` and `429` responses. The server rejects excess work immediately with `429` rather than queueing internally, which keeps pressure signals visible to the client.

### Tradeoffs

- the controller is heuristic rather than model-based
- the scheduler is single-process and event-loop driven
- correctness grading is simple and lightweight
- reports are JSON files rather than a more complex persistence layer

### Next

- richer result reporting and comparison across runs
- stronger answer grading than simple substring matching
- first-class controller tuning profiles exposed via CLI/config
- more scenario presets and regression-style performance checks

## Development

If you want to run the test suite locally:

```bash
uv pip install -e ".[dev]"
pytest
```

## Further Documentation

- [System Architecture](docs/system-architecture.md)
- [Inference Service](docs/inference-service.md)
- [Benchmark Controller Logic](docs/benchmark-controller.md)
- [CLI Metrics](docs/cli-metrics.md)
