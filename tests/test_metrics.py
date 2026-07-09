import time

from orchestrator.metrics import MetricsCollector


def test_throughput_trend_builds_recent_sparkline_samples() -> None:
    collector = MetricsCollector(total_rows=10, metrics_window_seconds=8)

    now = time.monotonic()
    collector._completion_events.extend(  # type: ignore[attr-defined]
        [
            now - 7.0,
            now - 6.0,
            now - 4.0,
            now - 1.0,
        ]
    )

    snapshot = collector.snapshot(
        retry_queue_depth=0,
        inflight_count=0,
        target_concurrency=1,
        launch_interval_ms=100,
        controller_mode="steady",
    )

    assert snapshot.throughput_trend_window_seconds == 15
    assert len(snapshot.throughput_trend_rps) == 15
    assert max(snapshot.throughput_trend_rps) > 0


def test_latency_percentiles_are_global_not_rolling() -> None:
    collector = MetricsCollector(total_rows=3, metrics_window_seconds=1)

    collector.record_success(100, correct=True)
    collector._trim(time.monotonic() + 60)  # type: ignore[attr-defined]
    collector.record_success(200, correct=True)
    collector.record_success(900, correct=False)

    snapshot = collector.snapshot(
        retry_queue_depth=0,
        inflight_count=0,
        target_concurrency=1,
        launch_interval_ms=100,
        controller_mode="steady",
    )

    assert snapshot.p50_latency_ms == 200
    assert snapshot.p95_latency_ms == 900
