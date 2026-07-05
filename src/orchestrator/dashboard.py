from __future__ import annotations

from rich.console import Group
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table

from orchestrator.metrics import MetricsSnapshot


def _format_eta(seconds: float | None) -> str:
    if seconds is None:
        return "-"

    total_seconds = max(0, int(round(seconds)))
    minutes, secs = divmod(total_seconds, 60)
    hours, mins = divmod(minutes, 60)

    if hours > 0:
        return f"{hours}h {mins}m"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def render_dashboard(snapshot: MetricsSnapshot) -> Panel:
    completed = snapshot.completed_rows
    total = max(snapshot.total_rows, 1)
    progress_percent = (completed / total) * 100

    progress_group = Group(
        ProgressBar(total=total, completed=completed, width=40),
        f"{completed}/{snapshot.total_rows} rows ({progress_percent:.1f}%)",
    )

    table = Table.grid(padding=(0, 2))
    table.add_column(justify="left")
    table.add_column(justify="right")

    table.add_row("Progress", progress_group)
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
    table.add_row("ETA", _format_eta(snapshot.eta_seconds))
    return Panel(table, title="Benchmark Orchestrator", border_style="cyan")
