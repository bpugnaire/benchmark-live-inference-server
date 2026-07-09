import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from orchestrator.metrics import MetricsSnapshot
from orchestrator.reporter import write_results
from orchestrator.task_models import TaskResult


def test_report_includes_required_global_and_per_benchmark_metrics(tmp_path: Path) -> None:
    started_at = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    finished_at = started_at + timedelta(seconds=10)
    snapshot = MetricsSnapshot(
        total_rows=3,
        completed_rows=3,
        successful_rows=2,
        permanent_failures=1,
        retry_queue_depth=0,
        inflight_count=0,
        target_concurrency=1,
        launch_interval_ms=100,
        controller_mode="steady",
        throughput_rps=0.2,
        rolling_throughput_rps=0.2,
        rolling_window_seconds=10,
        throughput_trend_rps=(),
        throughput_trend_window_seconds=15,
        p50_latency_ms=200,
        p95_latency_ms=800,
        accuracy=2 / 3,
        total_attempts=4,
        total_429s=1,
        eta_seconds=0,
    )
    task_results = [
        TaskResult(
            task_id="bench-1:1",
            benchmark_run_id="bench-1",
            row_id="1",
            question="q1",
            expected_answer="a1",
            answer="a1",
            correct=True,
            attempts=1,
            latency_ms=100,
            status="succeeded",
            completed_at=started_at.timestamp() + 1,
            completed_after_seconds=1.0,
        ),
        TaskResult(
            task_id="bench-1:2",
            benchmark_run_id="bench-1",
            row_id="2",
            question="q2",
            expected_answer="a2",
            answer="a2",
            correct=True,
            attempts=2,
            latency_ms=800,
            status="succeeded",
            completed_at=started_at.timestamp() + 5,
            completed_after_seconds=5.0,
        ),
        TaskResult(
            task_id="bench-1:3",
            benchmark_run_id="bench-1",
            row_id="3",
            question="q3",
            expected_answer="a3",
            answer=None,
            correct=False,
            attempts=1,
            latency_ms=None,
            status="permanent_failure",
            completed_at=started_at.timestamp() + 6,
            completed_after_seconds=6.0,
        ),
    ]

    report_path = write_results(
        results_dir=tmp_path,
        service_base_url="http://localhost:8000",
        started_at=started_at,
        finished_at=finished_at,
        metrics_snapshot=snapshot,
        task_results=task_results,
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    summary = report["summary"]
    benchmark = report["benchmark_runs"]["bench-1"]

    assert summary["wall_time_seconds"] == 10
    assert summary["total_requests"] == 4
    assert summary["failure_count"] == 1
    assert summary["p50_latency_ms"] == 200
    assert summary["p95_latency_ms"] == 800
    assert summary["throughput_rps"] == 0.2
    assert summary["accuracy"] == 2 / 3

    assert benchmark["wall_time_seconds"] == 6.0
    assert benchmark["total_requests"] == 4
    assert benchmark["failure_count"] == 1
    assert benchmark["p50_latency_ms"] == 100
    assert benchmark["p95_latency_ms"] == 800
    assert benchmark["throughput_rps"] == 2 / 6
    assert benchmark["accuracy"] == 2 / 3
