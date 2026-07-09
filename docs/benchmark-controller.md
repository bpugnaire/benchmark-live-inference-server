# Benchmark Controller Logic

This document explains how the benchmark orchestrator finds a high-throughput operating point without being told the inference server limits ahead of time.

The orchestrator is not a fixed-concurrency load generator. It is a feedback controller that continuously adjusts pressure using runtime signals from the server.

## Design goal

The server hides two important limits from the orchestrator:

- a requests-per-minute budget
- a maximum admitted in-flight concurrency

The orchestrator’s job is to get as close as possible to the real throughput ceiling while avoiding runaway overload and uncontrolled retries.

In practical terms, a good run looks like:

- high sustained throughput
- fast convergence after startup
- a controlled number of `429`s
- no permanent failure explosion

## Where the logic lives

The control loop is centered in [src/orchestrator/scheduler.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/scheduler.py), supported by:

- [src/orchestrator/retry_queue.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/retry_queue.py)
  delayed retry storage
- [src/orchestrator/metrics.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/metrics.py)
  rolling measurements and snapshots
- [src/orchestrator/inference_client.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/inference_client.py)
  normalized HTTP result handling
- [src/orchestrator/task_models.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/task_models.py)
  task state and persisted result structures

The scheduler owns the policy. Other modules exist to keep that policy focused and readable.

## Inputs the controller uses

The scheduler does not look inside the inference server. It reacts only to external signals:

- recent successful `200` responses
- recent `429 Too Many Requests` responses
- observed response latencies
- current in-flight task count
- retry queue depth

These signals are summarized by `MetricsCollector.recent_counts()` and `MetricsCollector.snapshot()`.

## The two control knobs

The controller manipulates two independent knobs:

### `target_concurrency`

This is the maximum number of tasks the scheduler is willing to keep in flight at once.

It answers the question:

"How many simultaneous requests should we allow ourselves to have outstanding?"

### `launch_interval`

This is the minimum spacing between request launches.

It answers the question:

"How quickly should we inject new work?"

Both are needed because they control different failure modes:

- if requests are slow, concurrency matters more
- if requests are fast but the RPM budget is low, pacing matters more
- if both are active, the scheduler needs both knobs to land near the true limit

## Data structures around the controller

The scheduler maintains three work pools:

### Ready queue

Implemented as a `deque` inside `AdaptiveScheduler`.

It contains tasks that are currently eligible to run.

### Retry queue

Implemented by `RetryQueue` as a min-heap ordered by `next_eligible_at`.

It contains tasks that should not be retried until some future time.

### In-flight set

Implemented as a dictionary from `task_id` to `asyncio.Task`.

It contains currently running HTTP requests.

These structures let the scheduler separate:

- work available right now
- work intentionally delayed
- work already launched

## Main loop structure

`AdaptiveScheduler.run()` calls `_run_loop()`, which repeats until:

- no ready work remains
- no delayed retries remain
- no requests are in flight

Each tick performs four operations:

1. promote ready retries back into the ready queue
2. adjust the controller from recent observations
3. dispatch more ready tasks if capacity allows
4. refresh the dashboard snapshot

The tick frequency is configurable through `ORCH_CONTROLLER_TICK_MS`.

## Dispatch logic

Dispatch lives in `_dispatch_ready_tasks()`.

A task may launch only if all of the following are true:

- the ready queue is non-empty
- `len(_inflight) < target_concurrency`
- enough time has elapsed since the previous launch

When a task launches:

1. its state becomes `IN_FLIGHT`
2. an `asyncio` task is created for `_execute_task()`
3. the task is inserted into `_inflight`
4. a callback removes it from `_inflight` when it completes

This is intentionally lightweight. The actual policy sits above it in `_adjust_controller()`.

## Success path

When `_execute_task()` receives a `200`:

1. the task becomes `SUCCEEDED`
2. the answer is graded with `grade_answer()`
3. `MetricsCollector.record_success()` records latency and outcome
4. a `TaskResult` is appended to the final result list

Successful completions are the main positive signal used by the controller to increase pressure.

## Rate-limit path

When `_execute_task()` receives a `429`:

1. `MetricsCollector.record_rate_limit()` increments attempts and total `429`s
2. if the retry budget is exhausted, the task becomes a permanent failure
3. otherwise, the task is placed back into the retry queue with a delayed `next_eligible_at`

The delay is computed by `_compute_retry_delay()` from:

- server-provided `Retry-After`
- a local exponential backoff term
- a scheduler-level global backoff term tied to the current launch interval
- a small random jitter

This multi-source delay is important because it prevents immediate retry loops and reduces synchronized retry bursts.

## Error path

For non-`429` failures:

1. `record_error()` increments attempt counts
2. the task is either retried with delay or marked as a permanent failure

The scheduler treats these as transient unless the retry budget is exhausted.

## Increase behavior

The controller uses additive pressure increases while the system looks healthy.

When recent successes exist and no recent `429`s exist:

- every `0.5s`, it lets pacing recover by shrinking `launch_interval`
- every `1.0s`, it probes further by increasing `target_concurrency`

There are two related mechanisms here:

### Pace recovery

The scheduler relaxes `launch_interval` downward over time. If the system has been quiet for longer since the last `429`, the recovery is more aggressive.

This prevents the scheduler from getting stuck at very slow launch intervals after a temporary backoff.

### Concurrency probing

The scheduler occasionally increments `target_concurrency` by one when work remains and recent `429`s are absent.

This is how it discovers extra headroom rather than stabilizing too early.

## Backoff behavior

Backoff is triggered only when the scheduler sees a new `429` event, not merely because an old `429` still appears in the rolling window.

That distinction matters. If the controller backed off repeatedly on the same stale signal, it would overreact and strand throughput.

When a new `429` is observed:

- `controller_mode` becomes `backoff`
- `target_concurrency` is multiplied by `0.7` and floored to at least `1`
- `launch_interval` is multiplied by `1.5`, capped by the configured maximum
- recovery timers are reset

This is the multiplicative-decrease side of the loop.

## Controller modes

The dashboard exposes simple high-level controller modes:

- `warmup`
  no strong success signal yet, still starting
- `steady`
  healthy operation, recovering pace, or probing cautiously
- `backoff`
  recent new `429` caused an immediate reduction in pressure

These are not separate schedulers. They are labels for the current control posture.

## Why retries are centralized

Retry strategy is deliberately scheduler-owned instead of task-owned.

If each worker independently slept and retried after a `429`, several problems would appear:

- retries would bunch together
- backoff would be uncoordinated
- global pressure would be harder to reason about
- observability would be worse

By putting retries through one `RetryQueue`, the orchestrator keeps the whole system coherent.

## Interaction with metrics

The controller depends on `MetricsCollector` for two categories of signal:

### Short-horizon counts

`recent_counts()` tells the scheduler:

- how many recent successes have occurred
- whether any recent `429`s are still appearing

This is the direct control input for `AdaptiveScheduler._adjust_controller()`.

### Snapshot state

`snapshot()` packages:

- throughput
- latency percentiles
- inflight depth
- retry queue depth
- mode
- ETA

That snapshot is rendered by the dashboard and written into the final run result.

## Interaction with queue loading and reporting

The controller sits in the middle of a larger pipeline:

1. `queue_loader.load_queue()` loads benchmark jobs.
2. `benchmark_loader.expand_benchmark_job()` converts rows into `InferenceTask`s.
3. `AdaptiveScheduler` resolves every task into a `TaskResult`.
4. `reporter.write_results()` persists run-level and row-level output.

This separation is important because it keeps control logic independent from input format and report shape.

## Relationship to convergence test mode

[src/orchestrator/test_mode.py](/Users/bpugnaire/Dev/github/benchmark-live-inference-server/src/orchestrator/test_mode.py) exercises the same scheduler against synthetic scenarios.

That means test mode is not a toy implementation. It is a harness around the real controller:

- the same scheduler
- the same metrics
- the same retry logic
- the same service contract

The only thing swapped is the model backend, which becomes a deterministic simulated latency source.

## Practical interpretation of “ideal values”

The orchestrator is not trying to infer the exact hidden configuration as named server settings.

Instead, it is trying to behave as if it had found them:

- enough concurrency to keep the service busy
- enough pacing discipline to respect the RPM budget
- enough backoff to recover quickly after crossing the limit

That is why the controller is intentionally heuristic. The goal is not parameter identification. The goal is fast convergence to a stable high-throughput regime.

## Trade-offs in the current design

The controller is intentionally simple and understandable:

- it uses a few timers and counters instead of a complex control-theory model
- it relies on `429` as the primary overload signal
- it assumes the server is honest about overload and retries

That simplicity is a strength for this project. It makes the behavior easier to explain, easier to tune, and easier to observe while the benchmark is running.
