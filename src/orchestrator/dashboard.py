from __future__ import annotations

from rich.console import Group
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from orchestrator.metrics import MetricsSnapshot


SPARKLINE_BARS = "▁▂▃▄▅▆▇█"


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


def _render_sparkline(samples: tuple[float, ...]) -> str:
    if not samples:
        return "-"

    peak = max(samples)
    if peak <= 0:
        return SPARKLINE_BARS[0] * len(samples)

    chars: list[str] = []
    for sample in samples:
        ratio = sample / peak
        index = min(len(SPARKLINE_BARS) - 1, int(round(ratio * (len(SPARKLINE_BARS) - 1))))
        chars.append(SPARKLINE_BARS[index] * 2)
    return "".join(chars)


def _render_throughput_trend(snapshot: MetricsSnapshot) -> Group:
    samples = snapshot.throughput_trend_rps
    sparkline = _render_sparkline(samples)
    if not samples:
        return Group("-", "No recent throughput data")

    window = snapshot.throughput_trend_window_seconds
    sparkline_width = len(sparkline)
    time_axis = f"{window}s ago"
    trailing_label = "now"
    gap = max(1, sparkline_width - len(time_axis) - len(trailing_label))
    return Group(
        sparkline,
        f"{time_axis}{' ' * gap}{trailing_label}",
    )


def _build_section(
    title: str,
    rows: list[tuple[str, object]],
    *,
    value_justify: str = "right",
) -> Group:
    label_width = max(len(label) for label, _ in rows)
    table = Table.grid(expand=True, padding=(0, 2))
    table.add_column(justify="left", width=label_width)
    table.add_column(justify=value_justify, ratio=1)
    for label, value in rows:
        table.add_row(label, value)
    return Group(Text(title, style="bold cyan"), table)


def render_dashboard(snapshot: MetricsSnapshot) -> Panel:
    completed = snapshot.completed_rows
    total = max(snapshot.total_rows, 1)
    progress_percent = (completed / total) * 100

    progress_group = Group(
        ProgressBar(total=total, completed=completed, width=40),
        f"{completed}/{snapshot.total_rows} rows ({progress_percent:.1f}%)",
    )

    progress_section = _build_section(
        "Run",
        [
            ("Progress", progress_group),
            ("ETA", _format_eta(snapshot.eta_seconds)),
        ],
        value_justify="left",
    )

    throughput_metrics = Table.grid(expand=True, padding=(0, 2))
    throughput_metrics.add_column(justify="left", width=len(f"Rolling ({snapshot.rolling_window_seconds}s)"))
    throughput_metrics.add_column(justify="right", ratio=1)
    throughput_metrics.add_row("Overall", f"{snapshot.throughput_rps:.2f} req/s")
    throughput_metrics.add_row(
        f"Rolling ({snapshot.rolling_window_seconds}s)",
        f"{snapshot.rolling_throughput_rps:.2f} req/s",
    )

    throughput_trend = _render_throughput_trend(snapshot)

    throughput_content = Table.grid(expand=True, padding=(0, 4))
    throughput_content.add_column(ratio=1)
    throughput_content.add_column(ratio=1)
    throughput_content.add_row(throughput_metrics, throughput_trend)

    throughput_section = Group(Text("Throughput", style="bold cyan"), throughput_content)

    controller_section = _build_section(
        "Controller",
        [
            ("Mode", snapshot.controller_mode),
            ("Concurrency", f"{snapshot.inflight_count}/{snapshot.target_concurrency}"),
            ("Launch interval", f"{snapshot.launch_interval_ms} ms"),
            ("Retry queue", str(snapshot.retry_queue_depth)),
            ("429s", str(snapshot.total_429s)),
        ],
    )

    outcomes_section = _build_section(
        "Responses",
        [
            ("Latency p50/p95", f"{snapshot.p50_latency_ms or '-'} ms / {snapshot.p95_latency_ms or '-'} ms"),
            ("Attempts", str(snapshot.total_attempts)),
            ("Failures", str(snapshot.permanent_failures)),
            ("Accuracy", f"{snapshot.accuracy:.2%}"),
        ],
    )

    controller_responses = Table.grid(expand=True, padding=(0, 4))
    controller_responses.add_column(ratio=1)
    controller_responses.add_column(ratio=1)
    controller_responses.add_row(controller_section, outcomes_section)

    layout = Group(
        progress_section,
        Text(""),
        throughput_section,
        Text(""),
        controller_responses,
    )
    return Panel(layout, title="Benchmark Orchestrator", border_style="cyan")
