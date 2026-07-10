from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from dataclasses import dataclass

from rich.console import Console
from rich.live import Live

from orchestrator.config import OrchestratorSettings
from orchestrator.dashboard import render_dashboard
from orchestrator.grader import grade_answer
from orchestrator.inference_client import InferenceServiceClient
from orchestrator.metrics import MetricsCollector, MetricsSnapshot
from orchestrator.retry_queue import RetryQueue
from orchestrator.task_models import InferenceTask, TaskResult, TaskState


@dataclass(slots=True)
class SchedulerRunResult:
    task_results: list[TaskResult]
    final_snapshot: MetricsSnapshot


class AdaptiveScheduler:
    def __init__(
        self,
        *,
        tasks: list[InferenceTask],
        client: InferenceServiceClient,
        settings: OrchestratorSettings,
        console: Console | None = None,
        show_dashboard: bool = True,
    ) -> None:
        self._settings = settings
        self._client = client
        self._console = console or Console()
        self._ready_queue = deque(tasks)
        self._retry_queue = RetryQueue()
        self._inflight: dict[str, asyncio.Task[None]] = {}
        self._metrics = MetricsCollector(
            total_rows=len(tasks),
            metrics_window_seconds=settings.orch_metrics_window_seconds,
        )
        self._results: list[TaskResult] = []
        self._show_dashboard = show_dashboard
        self._target_concurrency = settings.orch_initial_concurrency
        self._launch_interval_seconds = settings.orch_initial_launch_interval_ms / 1000.0
        self._controller_mode = "warmup"
        self._last_launch_at = 0.0
        self._last_pace_recovery_at = time.monotonic()
        self._last_concurrency_probe_at = time.monotonic()
        self._last_backoff_at = 0.0
        self._last_429_at = 0.0
        self._handled_total_429s = 0
        self._run_started_at = time.monotonic()

    async def run(self) -> SchedulerRunResult:
        self._run_started_at = time.monotonic()
        if self._show_dashboard:
            with Live(render_dashboard(self._snapshot()), console=self._console, refresh_per_second=5) as live:
                final_snapshot = await self._run_loop(live)
        else:
            final_snapshot = await self._run_loop()

        await self._client.aclose()
        self._results.sort(key=lambda item: (item.benchmark_run_id, int(item.row_id)))
        return SchedulerRunResult(task_results=self._results, final_snapshot=final_snapshot)

    async def _run_loop(self, live: Live | None = None) -> MetricsSnapshot:
        while not self._is_finished():
            now = time.monotonic()
            self._promote_ready_retries(now)
            self._adjust_controller(now)
            await self._dispatch_ready_tasks(now)
            if live is not None:
                live.update(render_dashboard(self._snapshot()))
            await asyncio.sleep(self._settings.orch_controller_tick_ms / 1000.0)

        final_snapshot = self._snapshot()
        if live is not None:
            live.update(render_dashboard(final_snapshot))
        return final_snapshot

    def _is_finished(self) -> bool:
        return not self._ready_queue and not self._retry_queue and not self._inflight

    def _promote_ready_retries(self, now: float) -> None:
        for task in self._retry_queue.pop_ready(now):
            task.state = TaskState.PENDING
            self._ready_queue.append(task)

    def _adjust_controller(self, now: float) -> None:
        recent_successes, recent_429s = self._metrics.recent_counts()
        inflight_count = len(self._inflight)
        min_launch_interval = self._settings.orch_min_launch_interval_ms / 1000.0
        max_launch_interval = self._settings.orch_max_launch_interval_ms / 1000.0

        if self._metrics.total_429s > self._handled_total_429s and now - self._last_backoff_at > 0.5:
            self._controller_mode = "backoff"
            self._target_concurrency = max(1, int(self._target_concurrency * 0.7))
            self._launch_interval_seconds = min(max_launch_interval, self._launch_interval_seconds * 1.5)
            self._last_backoff_at = now
            self._last_429_at = now
            self._last_pace_recovery_at = now
            self._last_concurrency_probe_at = now
            self._handled_total_429s = self._metrics.total_429s
            return

        if recent_429s == 0 and recent_successes > 0:
            self._controller_mode = "steady"

            # Always let pacing recover after a quiet period. This prevents the
            # scheduler from getting stranded at multi-second launch gaps after
            # a single 429.
            if now - self._last_pace_recovery_at >= 0.5:
                quiet_for = now - self._last_429_at
                if quiet_for >= 2.0:
                    self._launch_interval_seconds = max(min_launch_interval, self._launch_interval_seconds * 0.85)
                else:
                    self._launch_interval_seconds = max(min_launch_interval, self._launch_interval_seconds * 0.95)
                self._last_pace_recovery_at = now

        if self._ready_queue and recent_429s == 0 and recent_successes > 0:
            if now - self._last_concurrency_probe_at >= 1.0:
                self._controller_mode = "steady"
                self._target_concurrency += 1
                self._launch_interval_seconds = max(min_launch_interval, self._launch_interval_seconds * 0.85)
                self._last_concurrency_probe_at = now
                return

        if recent_429s == 0:
            self._controller_mode = "steady" if recent_successes else "warmup"

    async def _dispatch_ready_tasks(self, now: float) -> None:
        available_slots = self._target_concurrency - len(self._inflight)
        if available_slots <= 0 or not self._ready_queue:
            return

        if self._last_launch_at == 0.0:
            launches_due = 1
            launch_time_cursor = now - self._launch_interval_seconds
        else:
            elapsed_since_launch = now - self._last_launch_at
            launches_due = int(elapsed_since_launch / self._launch_interval_seconds)
            launch_time_cursor = self._last_launch_at

        launches_to_start = min(len(self._ready_queue), available_slots, launches_due)
        for _ in range(launches_to_start):
            task = self._ready_queue.popleft()
            task.state = TaskState.IN_FLIGHT
            asyncio_task = asyncio.create_task(self._execute_task(task))
            self._inflight[task.task_id] = asyncio_task
            asyncio_task.add_done_callback(
                lambda _, task_id=task.task_id: self._inflight.pop(task_id, None)
            )
            launch_time_cursor += self._launch_interval_seconds

        if launches_to_start > 0:
            self._last_launch_at = min(launch_time_cursor, now)

    async def _execute_task(self, task: InferenceTask) -> None:
        task.attempt_count += 1
        result = await self._client.infer(
            request_id=task.task_id,
            benchmark_run_id=task.benchmark_run_id,
            row_id=task.row_id,
            question=task.question,
        )

        if result.status_code == 200 and result.answer is not None and result.latency_ms is not None:
            task.state = TaskState.SUCCEEDED
            correct = grade_answer(task.expected_answer, result.answer)
            self._metrics.record_success(result.latency_ms, correct=correct)
            self._results.append(
                TaskResult(
                    task_id=task.task_id,
                    benchmark_run_id=task.benchmark_run_id,
                    row_id=task.row_id,
                    question=task.question,
                    expected_answer=task.expected_answer,
                    answer=result.answer,
                    correct=correct,
                    attempts=task.attempt_count,
                    latency_ms=result.latency_ms,
                    status="succeeded",
                    completed_at=time.time(),
                    completed_after_seconds=time.monotonic() - self._run_started_at,
                )
            )
            return

        if result.status_code == 429:
            self._metrics.record_rate_limit()
            if task.attempt_count >= self._settings.orch_max_retries_per_row:
                self._mark_permanent_failure(task)
                return

            task.state = TaskState.PENDING
            task.next_eligible_at = time.monotonic() + self._compute_retry_delay(task, result.retry_after_seconds)
            self._retry_queue.push(task)
            return

        self._metrics.record_error()
        if task.attempt_count >= self._settings.orch_max_retries_per_row:
            self._mark_permanent_failure(task)
            return

        task.state = TaskState.PENDING
        task.next_eligible_at = time.monotonic() + self._compute_retry_delay(task, 1)
        self._retry_queue.push(task)

    def _compute_retry_delay(self, task: InferenceTask, retry_after_seconds: int | None) -> float:
        local_backoff = min(8.0, 0.5 * (2 ** min(task.attempt_count - 1, 4)))
        jitter = random.uniform(0.0, 0.25)
        global_backoff = min(5.0, self._launch_interval_seconds * 2)
        return max(float(retry_after_seconds or 1), local_backoff, global_backoff) + jitter

    def _mark_permanent_failure(self, task: InferenceTask) -> None:
        task.state = TaskState.PERMANENT_FAILURE
        self._metrics.record_permanent_failure()
        self._results.append(
            TaskResult(
                task_id=task.task_id,
                benchmark_run_id=task.benchmark_run_id,
                row_id=task.row_id,
                question=task.question,
                expected_answer=task.expected_answer,
                answer=None,
                correct=False,
                attempts=task.attempt_count,
                latency_ms=None,
                status="permanent_failure",
                completed_at=time.time(),
                completed_after_seconds=time.monotonic() - self._run_started_at,
            )
        )

    def _snapshot(self) -> MetricsSnapshot:
        return self._metrics.snapshot(
            retry_queue_depth=len(self._retry_queue),
            inflight_count=len(self._inflight),
            target_concurrency=self._target_concurrency,
            launch_interval_ms=int(self._launch_interval_seconds * 1000),
            controller_mode=self._controller_mode,
        )

    def snapshot(self) -> MetricsSnapshot:
        return self._snapshot()
