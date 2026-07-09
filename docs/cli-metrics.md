# CLI Metrics

The benchmark CLI is designed to answer a simple operational question while a run is in progress:

"Are we keeping the server as busy as we safely can, and if not, why not?"

The live dashboard exists to make that answer visible without reading logs or waiting for the final JSON report.

## Where the metrics come from

The CLI dashboard is a two-stage pipeline:

1. [src/orchestrator/metrics.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/metrics.py)
   collects raw scheduler events and turns them into a `MetricsSnapshot`
2. [src/orchestrator/dashboard.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/dashboard.py)
   renders that snapshot into a Rich `Panel`

This separation matters because it keeps the computation stable even if the presentation changes.

## Snapshot model

`MetricsSnapshot` is the data contract between the scheduler and the UI.

It contains:

- run progress
- current controller settings
- throughput figures
- throughput trend bins
- latency percentiles
- retry queue depth
- total attempts and total `429`s
- accuracy and failures
- ETA

The scheduler never renders directly. It only asks `MetricsCollector.snapshot()` for a consistent summary.

## Event recording

`MetricsCollector` records three event classes:

### Success

`record_success(latency_ms, correct=...)` updates:

- total attempts
- completed rows
- successful rows
- correctness count
- completion timestamps
- latency timestamps

### Rate limit

`record_rate_limit()` updates:

- total attempts
- total `429`s
- attempt event history

### Error

`record_error()` updates:

- total attempts
- non-success attempt history

Permanent failures are counted separately through `record_permanent_failure()`.

## Time windows

There are two important windows in the current dashboard.

### Metrics window

Configured by `ORCH_METRICS_WINDOW_SECONDS` and stored in the collector as `metrics_window_seconds`.

This window governs:

- recent success count
- recent `429` count

It is primarily used by the controller itself.

Latency percentiles are intentionally not trimmed by this window; they are global run metrics so the live dashboard matches the final result report.

### Throughput window

Defined in [src/orchestrator/metrics.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/metrics.py) as:

`THROUGHPUT_WINDOW_SECONDS = 15`

This separate fixed window governs:

- rolling throughput
- sparkline trend data

The dashboard uses a fixed 15-second horizon because it is visually easier to interpret and keeps the rolling number aligned with the sparkline.

## Metric definitions

### Progress

Shown in the `Run` section.

Computed from:

- `completed_rows`
- `total_rows`

The progress bar and percentage track fully resolved rows, not attempts.

That means a row only advances progress when it either:

- succeeds
- becomes a permanent failure

### ETA

Computed as:

`remaining_rows / rolling_throughput_rps`

ETA is based on recent throughput, not total-run average throughput. That makes it more responsive to changing controller behavior.

If rolling throughput is zero, ETA is shown as unavailable.

### Overall throughput

Displayed in the `Throughput` section as `Overall`.

Computed as:

`successful_rows / total_elapsed_seconds_since_start`

This is the global average throughput across the entire run.

Use it to answer:

"How fast has the run been overall so far?"

### Rolling throughput

Displayed as `Rolling (15s)`.

Computed as:

`successful_completions_in_last_15_seconds / effective_window_seconds`

The effective window is clamped during startup so the metric is still meaningful before 15 full seconds have elapsed.

Use it to answer:

"What throughput are we achieving right now?"

This is usually the most useful number for understanding whether the controller has converged.

### Throughput trend

The trend is the sparkline next to the throughput metrics.

It is built from 1-second bins across the last 15 seconds. Each bin stores:

`completions_in_that_second / 1.0`

The visual is normalized relative to the highest bin currently in view, which makes changes in recent shape easier to see.

Interpretation:

- a rising line suggests ramp-up or recovery
- a flat high line suggests steady operation
- visible dips can indicate backoff, retries, or temporary starvation

The trend is intentionally a shape indicator, not an absolute scale chart.

### Controller mode

Displayed in the `Controller` section.

Possible values:

- `warmup`
- `steady`
- `backoff`

This is a human-readable summary of the scheduler’s current control posture.

### Concurrency

Displayed as:

`inflight_count / target_concurrency`

Interpretation:

- the left number is how many requests are currently active
- the right number is the scheduler’s current ceiling

If the left value sits far below the right value for long periods while work remains, pacing may be the limiting factor.

### Launch interval

The minimum spacing between request launches, shown in milliseconds.

This is one of the controller’s two main actuators. If it rises sharply, the scheduler is backing off. If it falls gradually, the scheduler is recovering or probing.

### Retry queue

The number of tasks currently delayed for future retry.

This is useful for spotting overload spillover:

- a low stable number is normal
- a growing number can indicate excessive `429`s or repeated transient failures

### `429s`

The total number of rate-limited attempts observed so far.

This is cumulative for the run, not just the current window.

A non-zero value is not automatically bad. In aggressive probing scenarios, a small number of `429`s is expected. What matters is whether they help the controller settle near the true ceiling.

### Latency p50 / p95

Computed from all successful request latencies observed so far in the run.

These percentiles answer two different questions:

- p50: what does a typical admitted request cost across the run?
- p95: how bad are the slower admitted requests across the run?

They are global because the final benchmark report is required to include run-level p50/p95 latency.

### Attempts

Total number of HTTP attempts made so far, including:

- successful requests
- rate-limited requests
- errored requests

Because retries count as new attempts, this number is usually larger than completed rows.

### Failures

The number of rows that exhausted the retry budget and became permanent failures.

This is row-level failure count, not request-level error count.

### Accuracy

Computed as:

`correct_rows / completed_rows`

Correctness is currently derived from [src/orchestrator/grader.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/grader.py), which uses a simple case-insensitive substring heuristic.

That makes the metric lightweight and fast, but it should be interpreted as benchmark convenience rather than deep semantic evaluation.

## Dashboard layout

The current UI in [src/orchestrator/dashboard.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/dashboard.py) is organized into three blocks:

### Run

- progress bar
- progress counts
- ETA

### Throughput

- overall throughput
- rolling 15-second throughput
- 15-second sparkline trend

### Controller and Responses

These are shown side by side:

- controller state on the left
- outcome and quality metrics on the right

That layout groups control inputs separately from response outcomes, which makes the panel easier to scan during live tuning.

## How the dashboard updates

The dashboard is refreshed from inside `AdaptiveScheduler.run()` using Rich `Live`.

Each controller tick:

1. the scheduler updates internal state
2. a fresh `MetricsSnapshot` is built
3. `render_dashboard(snapshot)` returns a new Rich panel
4. the live display is updated

Because the dashboard is driven from snapshots, there is no hidden UI state to keep in sync.

## Relationship to final reports

The CLI is optimized for live observability, while the final report in [src/orchestrator/reporter.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/reporter.py) is optimized for post-run analysis.

The live panel emphasizes:

- current pressure
- recent throughput
- global latency percentiles
- visible convergence

The JSON report emphasizes:

- run summary
- row-level outcomes
- per-benchmark accuracy and failure totals

Together, they cover both real-time monitoring and offline inspection.
