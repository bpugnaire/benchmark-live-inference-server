from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from orchestrator.metrics import MetricsSnapshot
from orchestrator.task_models import TaskResult


def _latency_percentiles(items: list[TaskResult]) -> tuple[int | None, int | None]:
    latencies = sorted(item.latency_ms for item in items if item.latency_ms is not None)
    if not latencies:
        return None, None

    def percentile(rank: float) -> int:
        index = max(0, min(len(latencies) - 1, math.ceil(len(latencies) * rank) - 1))
        return latencies[index]

    return percentile(0.50), percentile(0.95)


def write_results(
    *,
    results_dir: Path,
    service_base_url: str,
    started_at: datetime,
    finished_at: datetime,
    metrics_snapshot: MetricsSnapshot,
    task_results: list[TaskResult],
) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    run_id = started_at.astimezone(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    output_path = results_dir / f"run_{run_id}.json"

    grouped: dict[str, list[TaskResult]] = defaultdict(list)
    for result in task_results:
        grouped[result.benchmark_run_id].append(result)

    benchmark_runs = {}
    for benchmark_run_id, items in grouped.items():
        successes = sum(1 for item in items if item.status == "succeeded")
        correct = sum(1 for item in items if item.correct)
        p50_latency_ms, p95_latency_ms = _latency_percentiles(items)
        completed_after_seconds = [
            item.completed_after_seconds
            for item in items
            if item.completed_after_seconds is not None
        ]
        wall_time_seconds = max(completed_after_seconds) if completed_after_seconds else 0.0
        benchmark_runs[benchmark_run_id] = {
            "total_rows": len(items),
            "total_requests": sum(item.attempts for item in items),
            "successful_rows": successes,
            "failure_count": len(items) - successes,
            "permanent_failures": len(items) - successes,
            "accuracy": correct / len(items) if items else 0.0,
            "wall_time_seconds": wall_time_seconds,
            "throughput_rps": successes / wall_time_seconds if wall_time_seconds > 0 else 0.0,
            "p50_latency_ms": p50_latency_ms,
            "p95_latency_ms": p95_latency_ms,
        }

    payload = {
        "run_id": run_id,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "wall_time_seconds": (finished_at - started_at).total_seconds(),
        "service_base_url": service_base_url,
        "summary": {
            "wall_time_seconds": (finished_at - started_at).total_seconds(),
            "total_requests": metrics_snapshot.total_attempts,
            "total_requests_attempted": metrics_snapshot.total_attempts,
            "total_rows": metrics_snapshot.total_rows,
            "successful_rows": metrics_snapshot.successful_rows,
            "failure_count": metrics_snapshot.permanent_failures,
            "permanent_failures": metrics_snapshot.permanent_failures,
            "accuracy": metrics_snapshot.accuracy,
            "total_429s": metrics_snapshot.total_429s,
            "throughput_rps": metrics_snapshot.throughput_rps,
            "p50_latency_ms": metrics_snapshot.p50_latency_ms,
            "p95_latency_ms": metrics_snapshot.p95_latency_ms,
        },
        "benchmark_runs": benchmark_runs,
        "rows": [asdict(item) for item in task_results],
    }

    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path
