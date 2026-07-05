from __future__ import annotations

from rich.panel import Panel
from rich.table import Table

from orchestrator.metrics import MetricsSnapshot


def render_dashboard(snapshot: MetricsSnapshot) -> Panel:
    table = Table.grid(padding=(0, 2))
    table.add_column(justify="left")
    table.add_column(justify="right")

    table.add_row(
        "Progress",
        f"{snapshot.completed_rows}/{snapshot.total_rows} rows",
    )
    table.add_row("Throughput", f"{snapshot.throughput_rps:.2f} req/s")
    table.add_row("Rolling throughput", f"{snapshot.rolling_throughput_rps:.2f} req/s")
    table.add_row(
        "Latency p50/p95",
        f"{snapshot.p50_latency_ms or '-'} ms / {snapshot.p95_latency_ms or '-'} ms",
    )
    table.add_row("Controller", snapshot.controller_mode)
    table.add_row(
        "Concurrency",
        f"{snapshot.inflight_count}/{snapshot.target_concurrency}",
    )
    table.add_row("Launch interval", f"{snapshot.launch_interval_ms} ms")
    table.add_row("Retry queue", str(snapshot.retry_queue_depth))
    table.add_row("429s", str(snapshot.total_429s))
    table.add_row("Attempts", str(snapshot.total_attempts))
    table.add_row("Failures", str(snapshot.permanent_failures))
    table.add_row("Accuracy", f"{snapshot.accuracy:.2%}")
    table.add_row(
        "ETA",
        f"{snapshot.eta_seconds:.1f}s" if snapshot.eta_seconds is not None else "-",
    )
    return Panel(table, title="Benchmark Orchestrator", border_style="cyan")
