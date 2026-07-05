from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from orchestrator.metrics import MetricsSnapshot
from orchestrator.task_models import TaskResult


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
        benchmark_runs[benchmark_run_id] = {
            "total_rows": len(items),
            "successful_rows": successes,
            "permanent_failures": len(items) - successes,
            "accuracy": (
                sum(1 for item in items if item.correct) / successes if successes else 0.0
            ),
        }

    payload = {
        "run_id": run_id,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "wall_time_seconds": (finished_at - started_at).total_seconds(),
        "service_base_url": service_base_url,
        "summary": {
            "total_requests_attempted": metrics_snapshot.total_attempts,
            "total_rows": metrics_snapshot.total_rows,
            "successful_rows": metrics_snapshot.successful_rows,
            "permanent_failures": metrics_snapshot.permanent_failures,
            "accuracy": metrics_snapshot.accuracy,
            "total_429s": metrics_snapshot.total_429s,
            "throughput_rps": metrics_snapshot.throughput_rps,
        },
        "benchmark_runs": benchmark_runs,
        "rows": [asdict(item) for item in task_results],
    }

    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path
