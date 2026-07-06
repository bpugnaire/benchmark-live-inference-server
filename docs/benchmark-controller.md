# Benchmark Controller Logic

This note explains how the benchmark orchestrator discovers a good operating point for the inference service without being told the service limits ahead of time.

## Goal

The inference service has two hidden constraints:

- a maximum requests-per-minute budget
- a maximum number of in-flight requests

The orchestrator does not know these values directly. Instead, it tries to maximize throughput using only runtime signals:

- successful `200` responses
- `429 Too Many Requests` responses
- observed latency

The controller is intentionally simple: it behaves like a lightweight additive-increase / multiplicative-decrease loop.

## Core idea

The scheduler controls two knobs at the same time:

1. `target_concurrency`
   This is the maximum number of requests the orchestrator is willing to keep in flight.

2. `launch_interval`
   This is the minimum delay between request launches.

These knobs matter for different reasons:

- if latency is high, concurrency is the main lever
- if requests are fast, launch pacing is the main lever
- if both matter, the controller has to manage both together

## Inputs the controller watches

The controller updates itself from a rolling metrics window:

- recent successful requests
- recent `429` responses
- current in-flight request count
- retry queue depth

It also tracks:

- the time of the last new `429`
- the time of the last pace recovery step
- the time of the last concurrency probe

## How dispatch works

The orchestrator maintains:

- a ready queue of tasks
- a retry queue for tasks delayed after `429`s
- an in-flight set of active HTTP requests

On each control tick it:

1. moves eligible retries back into the ready queue
2. updates controller state
3. launches more tasks if:
   - there is ready work
   - `inflight < target_concurrency`
   - enough time has passed since the previous launch

## How it increases pressure

When the controller sees recent success and no recent `429`s, it increases pressure gradually:

- every `0.5s`, it reduces `launch_interval`
- every `1.0s`, it probes by increasing `target_concurrency`

This is the additive-increase part of the algorithm. The idea is:

- speed up slowly while things are healthy
- keep probing for unused headroom
- avoid making a large jump that causes a retry storm

## How it backs off

When a new `429` appears, the controller treats it as a global pressure signal.

It reacts immediately by:

- reducing `target_concurrency`
- increasing `launch_interval`
- resetting the pace-recovery and concurrency-probe timers

This is the multiplicative-decrease part of the algorithm.

Importantly, the controller only backs off on new `429` events. It does not keep backing off over and over just because an old `429` is still present in the rolling metrics window.

## Why retries are scheduler-managed

A `429` is not treated as a permanent row failure.

Instead:

- the task is re-enqueued with delay
- the delay uses the max of:
  - `Retry-After` from the service
  - a local exponential backoff
  - a small global backoff signal from the scheduler

This prevents hot-loop retries and keeps the whole system coordinated. If each worker slept and retried independently, retries could synchronize into bursts and make convergence worse.

## What “ideal values” means here

The controller is not trying to recover the exact server configuration as explicit numbers.

It is trying to find a good operating point that behaves as if it had discovered them:

- enough concurrency to keep the service busy
- enough pacing discipline to stay near the rate limit
- few enough `429`s to avoid wasting too much work

In practice, a good result looks like:

- rolling throughput close to the theoretical envelope
- a low but non-zero number of `429`s in difficult scenarios
- stable convergence after an early probing phase

## How to interpret convergence test mode

`benchmark-test-mode` compares observed throughput to a theoretical upper bound.

Two different ceilings matter:

1. Steady-state ceiling
   This is the long-run limit:

   `min(max_rpm / 60, max_concurrency / latency_seconds)`

2. Cold-start envelope
   The service uses a token bucket, so it can burst above steady-state throughput early in a run while the bucket is still full.

That is why the convergence report shows a larger theoretical envelope at early checkpoints in RPM-limited scenarios.

## Why some scenarios show many 429s

In very low-RPM scenarios, the controller may intentionally probe into the limit a few times before settling down.

That is acceptable if:

- final utilization is high
- the retry queue stays controlled
- throughput converges to the correct envelope

If `429`s become large without improving throughput, that is a sign the controller is too aggressive.

## Summary

The benchmark controller is a pragmatic feedback loop:

- increase carefully while healthy
- back off quickly on `429`
- retry centrally, not independently
- control both concurrency and pacing

It does not aim to model the service perfectly. It aims to reach a high-throughput, stable operating point quickly using only the signals available from a real client.
