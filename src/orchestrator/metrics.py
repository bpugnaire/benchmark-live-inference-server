from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass

THROUGHPUT_WINDOW_SECONDS = 15


@dataclass(slots=True)
class MetricsSnapshot:
    total_rows: int
    completed_rows: int
    successful_rows: int
    permanent_failures: int
    retry_queue_depth: int
    inflight_count: int
    target_concurrency: int
    launch_interval_ms: int
    controller_mode: str
    throughput_rps: float
    rolling_throughput_rps: float
    rolling_window_seconds: int
    throughput_trend_rps: tuple[float, ...]
    throughput_trend_window_seconds: int
    p50_latency_ms: int | None
    p95_latency_ms: int | None
    accuracy: float
    total_attempts: int
    total_429s: int
    eta_seconds: float | None


class MetricsCollector:
    def __init__(self, *, total_rows: int, metrics_window_seconds: int) -> None:
        self.total_rows = total_rows
        self.metrics_window_seconds = metrics_window_seconds
        self.started_at = time.monotonic()
        self.completed_rows = 0
        self.successful_rows = 0
        self.correct_rows = 0
        self.permanent_failures = 0
        self.total_attempts = 0
        self.total_429s = 0
        self._attempt_events: deque[tuple[float, int]] = deque()
        self._completion_events: deque[float] = deque()
        self._latencies_ms: deque[tuple[float, int]] = deque()

    def record_success(self, latency_ms: int, *, correct: bool) -> None:
        now = time.monotonic()
        self.total_attempts += 1
        self.completed_rows += 1
        self.successful_rows += 1
        if correct:
            self.correct_rows += 1
        self._attempt_events.append((now, 200))
        self._completion_events.append(now)
        self._latencies_ms.append((now, latency_ms))
        self._trim(now)

    def record_rate_limit(self) -> None:
        now = time.monotonic()
        self.total_attempts += 1
        self.total_429s += 1
        self._attempt_events.append((now, 429))
        self._trim(now)

    def record_error(self) -> None:
        now = time.monotonic()
        self.total_attempts += 1
        self._attempt_events.append((now, 599))
        self._trim(now)

    def record_permanent_failure(self) -> None:
        self.completed_rows += 1
        self.permanent_failures += 1

    def recent_counts(self) -> tuple[int, int]:
        now = time.monotonic()
        self._trim(now)
        successes = sum(1 for _, code in self._attempt_events if code == 200)
        rate_limits = sum(1 for _, code in self._attempt_events if code == 429)
        return successes, rate_limits

    def snapshot(
        self,
        *,
        retry_queue_depth: int,
        inflight_count: int,
        target_concurrency: int,
        launch_interval_ms: int,
        controller_mode: str,
    ) -> MetricsSnapshot:
        now = time.monotonic()
        self._trim(now)
        elapsed = max(now - self.started_at, 1e-6)
        rolling_window = min(self._throughput_window_seconds(), max(now - self.started_at, 1))
        rolling_throughput = len(self._completion_events) / rolling_window
        throughput_trend_window_seconds = self._throughput_window_seconds()
        throughput_trend = self._throughput_trend(
            now=now,
            window_seconds=float(throughput_trend_window_seconds),
            bucket_seconds=1.0,
        )
        throughput = self.successful_rows / elapsed
        p50_latency, p95_latency = self._latency_percentiles()
        accuracy = self.correct_rows / self.completed_rows if self.completed_rows else 0.0
        remaining = self.total_rows - self.completed_rows
        eta = remaining / rolling_throughput if rolling_throughput > 0 else None
        return MetricsSnapshot(
            total_rows=self.total_rows,
            completed_rows=self.completed_rows,
            successful_rows=self.successful_rows,
            permanent_failures=self.permanent_failures,
            retry_queue_depth=retry_queue_depth,
            inflight_count=inflight_count,
            target_concurrency=target_concurrency,
            launch_interval_ms=launch_interval_ms,
            controller_mode=controller_mode,
            throughput_rps=throughput,
            rolling_throughput_rps=rolling_throughput,
            rolling_window_seconds=int(rolling_window),
            throughput_trend_rps=throughput_trend,
            throughput_trend_window_seconds=throughput_trend_window_seconds,
            p50_latency_ms=p50_latency,
            p95_latency_ms=p95_latency,
            accuracy=accuracy,
            total_attempts=self.total_attempts,
            total_429s=self.total_429s,
            eta_seconds=eta,
        )

    def _throughput_trend_window_seconds(self) -> int:
        return self._throughput_window_seconds()

    def _throughput_window_seconds(self) -> int:
        return THROUGHPUT_WINDOW_SECONDS

    def _throughput_trend(
        self,
        *,
        now: float,
        window_seconds: float,
        bucket_seconds: float,
    ) -> tuple[float, ...]:
        if window_seconds <= 0 or bucket_seconds <= 0:
            return ()

        bins = max(1, int(window_seconds / bucket_seconds))
        bucket_counts = [0] * bins

        for completed_at in self._completion_events:
            age = now - completed_at
            if age < 0 or age > window_seconds:
                continue

            index = min(bins - 1, int((window_seconds - age) / bucket_seconds))
            bucket_counts[index] += 1

        return tuple(count / bucket_seconds for count in bucket_counts)

    def _trim(self, now: float) -> None:
        cutoff = now - self.metrics_window_seconds
        completion_cutoff = now - self._throughput_trend_window_seconds()
        while self._attempt_events and self._attempt_events[0][0] < cutoff:
            self._attempt_events.popleft()
        while self._completion_events and self._completion_events[0] < completion_cutoff:
            self._completion_events.popleft()
        while self._latencies_ms and self._latencies_ms[0][0] < cutoff:
            self._latencies_ms.popleft()

    def _latency_percentiles(self) -> tuple[int | None, int | None]:
        latencies = sorted(latency for _, latency in self._latencies_ms)
        if not latencies:
            return None, None

        def percentile(rank: float) -> int:
            index = max(0, min(len(latencies) - 1, math.ceil(rank * len(latencies)) - 1))
            return latencies[index]

        return percentile(0.50), percentile(0.95)
