from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum


class TaskState(str, Enum):
    PENDING = "pending"
    IN_FLIGHT = "in_flight"
    SUCCEEDED = "succeeded"
    PERMANENT_FAILURE = "permanent_failure"


@dataclass(slots=True)
class BenchmarkRunJob:
    benchmark_run_id: str
    csv_path: str


@dataclass(slots=True)
class InferenceTask:
    task_id: str
    benchmark_run_id: str
    row_id: str
    question: str
    expected_answer: str
    attempt_count: int = 0
    first_enqueued_at: float = field(default_factory=time.monotonic)
    next_eligible_at: float = field(default_factory=time.monotonic)
    state: TaskState = TaskState.PENDING


@dataclass(slots=True)
class TaskResult:
    task_id: str
    benchmark_run_id: str
    row_id: str
    question: str
    expected_answer: str
    answer: str | None
    correct: bool
    attempts: int
    latency_ms: int | None
    status: str
    completed_at: float
    completed_after_seconds: float | None = None
