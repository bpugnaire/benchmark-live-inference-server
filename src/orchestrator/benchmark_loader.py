from __future__ import annotations

import csv
from pathlib import Path

from orchestrator.task_models import BenchmarkRunJob, InferenceTask


def expand_benchmark_job(job: BenchmarkRunJob) -> list[InferenceTask]:
    tasks: list[InferenceTask] = []
    with Path(job.csv_path).open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for index, row in enumerate(reader, start=1):
            question = (row.get("question") or "").strip()
            expected_answer = (row.get("expected_answer") or "").strip()
            if not question or not expected_answer:
                raise ValueError(
                    f"Benchmark row {index} in {job.csv_path} must include question and expected_answer"
                )

            row_id = str(row.get("row_id") or index)
            tasks.append(
                InferenceTask(
                    task_id=f"{job.benchmark_run_id}:{row_id}",
                    benchmark_run_id=job.benchmark_run_id,
                    row_id=row_id,
                    question=question,
                    expected_answer=expected_answer,
                )
            )
    return tasks
