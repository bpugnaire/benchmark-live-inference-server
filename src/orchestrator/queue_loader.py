from __future__ import annotations

import json
from pathlib import Path

from orchestrator.task_models import BenchmarkRunJob


def load_queue(queue_path: str | Path) -> list[BenchmarkRunJob]:
    path = Path(queue_path)
    jobs: list[BenchmarkRunJob] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            payload = json.loads(stripped)
            benchmark_id = payload.get("benchmark_id")
            csv_path = payload.get("csv_path")
            if not benchmark_id or not csv_path:
                raise ValueError(f"Invalid queue entry on line {line_number}: {stripped}")
            jobs.append(
                BenchmarkRunJob(
                    benchmark_run_id=str(benchmark_id),
                    csv_path=str((path.parent / csv_path).resolve()),
                )
            )
    return jobs
