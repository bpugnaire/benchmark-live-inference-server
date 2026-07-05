from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from httpx import ASGITransport
from rich.console import Console
from rich.table import Table

from inference_service.app import create_app
from inference_service.config import InferenceServiceSettings
from orchestrator.config import OrchestratorSettings
from orchestrator.inference_client import InferenceServiceClient
from orchestrator.scheduler import AdaptiveScheduler
from orchestrator.task_models import InferenceTask, TaskResult


@dataclass(slots=True)
class TestScenario:
    name: str
    max_rpm: int
    max_concurrency: int
    latency_ms: int


@dataclass(slots=True)
class ConvergencePoint:
    completion_count: int
    elapsed_seconds: float
    observed_rps: float
    theoretical_rps: float
    utilization_ratio: float


@dataclass(slots=True)
class ScenarioReport:
    scenario_name: str
    max_rpm: int
    max_concurrency: int
    latency_ms: int
    steady_state_rps: float
    horizon_theoretical_rps: float
    final_observed_rps: float
    final_utilization_ratio: float
    time_to_90pct_seconds: float | None
    total_429s: int
    points: list[ConvergencePoint]


DEFAULT_SCENARIOS = [
    TestScenario(name="rpm-bound", max_rpm=60, max_concurrency=4, latency_ms=250),
    TestScenario(name="balanced", max_rpm=180, max_concurrency=2, latency_ms=400),
    TestScenario(name="concurrency-bound", max_rpm=600, max_concurrency=1, latency_ms=300),
]


class SimulatedOllamaClient:
    def __init__(self, *, latency_ms: int) -> None:
        self._latency_seconds = latency_ms / 1000.0

    async def generate_answer(self, question: str) -> str:
        await asyncio.sleep(self._latency_seconds)
        return "ok"

    async def aclose(self) -> None:
        return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run convergence checks against fixed inference-service scenarios."
    )
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--step", type=int, default=10)
    return parser


def theoretical_rps_for(scenario: TestScenario) -> float:
    rpm_ceiling = scenario.max_rpm / 60.0
    concurrency_ceiling = scenario.max_concurrency / (scenario.latency_ms / 1000.0)
    return min(rpm_ceiling, concurrency_ceiling)


def cold_start_theoretical_rps(scenario: TestScenario, completion_count: int) -> float:
    refill_rate = scenario.max_rpm / 60.0
    initial_tokens = scenario.max_rpm
    concurrency_capacity = scenario.max_concurrency / (scenario.latency_ms / 1000.0)

    concurrency_limited_seconds = completion_count / concurrency_capacity
    if completion_count <= initial_tokens:
        rpm_limited_seconds = 0.0
    else:
        rpm_limited_seconds = (completion_count - initial_tokens) / refill_rate

    lower_bound_seconds = max(concurrency_limited_seconds, rpm_limited_seconds, 1e-6)
    return completion_count / lower_bound_seconds


def build_tasks(sample_count: int) -> list[InferenceTask]:
    return [
        InferenceTask(
            task_id=f"convergence:{index}",
            benchmark_run_id="convergence",
            row_id=str(index),
            question=f"synthetic-question-{index}",
            expected_answer="ok",
        )
        for index in range(1, sample_count + 1)
    ]


def build_points(
    *,
    results: list[TaskResult],
    scenario: TestScenario,
    step: int,
) -> list[ConvergencePoint]:
    successful = [result for result in results if result.status == "succeeded"]
    points: list[ConvergencePoint] = []

    for index, result in enumerate(successful, start=1):
        if result.completed_after_seconds is None:
            continue
        if index % step != 0 and index != len(successful):
            continue

        observed_rps = index / max(result.completed_after_seconds, 1e-6)
        theoretical_rps = cold_start_theoretical_rps(scenario, index)
        utilization_ratio = observed_rps / theoretical_rps if theoretical_rps > 0 else 0.0
        points.append(
            ConvergencePoint(
                completion_count=index,
                elapsed_seconds=result.completed_after_seconds,
                observed_rps=observed_rps,
                theoretical_rps=theoretical_rps,
                utilization_ratio=utilization_ratio,
            )
        )

    return points


def ascii_bar(ratio: float, width: int = 24) -> str:
    clamped = max(0.0, min(ratio, 1.2))
    filled = min(width, int(round((clamped / 1.2) * width)))
    return f"[{'#' * filled}{'.' * (width - filled)}]"


def format_seconds(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    if seconds >= 60:
        minutes = int(seconds // 60)
        remainder = int(round(seconds % 60))
        return f"{minutes}m {remainder}s"
    return f"{seconds:.1f}s"


async def run_scenario(
    scenario: TestScenario,
    *,
    sample_count: int,
    step: int,
    results_dir: Path,
) -> ScenarioReport:
    service_settings = InferenceServiceSettings(
        SERVICE_MAX_RPM=scenario.max_rpm,
        SERVICE_MAX_CONCURRENCY=scenario.max_concurrency,
    )
    app = create_app(service_settings, ollama_client=SimulatedOllamaClient(latency_ms=scenario.latency_ms))
    client = InferenceServiceClient(
        base_url="http://testserver",
        timeout_seconds=30,
        transport=ASGITransport(app=app),
    )
    orchestrator_settings = OrchestratorSettings(
        ORCH_RESULTS_DIR=results_dir,
        ORCH_CONTROLLER_TICK_MS=50,
        ORCH_INITIAL_CONCURRENCY=1,
        ORCH_INITIAL_LAUNCH_INTERVAL_MS=200,
        ORCH_MIN_LAUNCH_INTERVAL_MS=10,
        ORCH_MAX_LAUNCH_INTERVAL_MS=5000,
        ORCH_MAX_RETRIES_PER_ROW=30,
        ORCH_METRICS_WINDOW_SECONDS=10,
    )
    scheduler = AdaptiveScheduler(
        tasks=build_tasks(sample_count),
        client=client,
        settings=orchestrator_settings,
        console=Console(quiet=True),
        show_dashboard=False,
    )
    run_result = await scheduler.run()
    steady_state_cap = theoretical_rps_for(scenario)
    points = build_points(results=run_result.task_results, scenario=scenario, step=step)
    final_point = points[-1]
    time_to_90 = next((point.elapsed_seconds for point in points if point.utilization_ratio >= 0.9), None)
    return ScenarioReport(
        scenario_name=scenario.name,
        max_rpm=scenario.max_rpm,
        max_concurrency=scenario.max_concurrency,
        latency_ms=scenario.latency_ms,
        steady_state_rps=steady_state_cap,
        horizon_theoretical_rps=final_point.theoretical_rps,
        final_observed_rps=final_point.observed_rps,
        final_utilization_ratio=final_point.utilization_ratio,
        time_to_90pct_seconds=time_to_90,
        total_429s=run_result.final_snapshot.total_429s,
        points=points,
    )


def write_report(results_dir: Path, scenario_reports: list[ScenarioReport]) -> tuple[Path, Path]:
    results_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    json_path = results_dir / f"convergence_{timestamp}.json"
    md_path = results_dir / f"convergence_{timestamp}.md"

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "scenarios": [
            {
                **asdict(report),
                "points": [asdict(point) for point in report.points],
            }
            for report in scenario_reports
        ],
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = ["# Convergence Report", ""]
    for report in scenario_reports:
        lines.append(f"## {report.scenario_name}")
        lines.append("")
        lines.append(
            f"- Service config: RPM={report.max_rpm}, concurrency={report.max_concurrency}, latency={report.latency_ms}ms"
        )
        lines.append(f"- Steady-state ceiling: {report.steady_state_rps:.2f} req/s")
        lines.append(
            f"- Cold-start envelope at final checkpoint: {report.horizon_theoretical_rps:.2f} req/s"
        )
        lines.append(f"- Final observed throughput: {report.final_observed_rps:.2f} req/s")
        lines.append(f"- Final utilization: {report.final_utilization_ratio:.1%}")
        lines.append(f"- Time to 90% of ceiling: {format_seconds(report.time_to_90pct_seconds)}")
        lines.append(f"- Total 429s: {report.total_429s}")
        lines.append("")
        lines.append("| completions | elapsed | observed req/s | theoretical req/s | utilization | visual |")
        lines.append("|---:|---:|---:|---:|---:|:---|")
        for point in report.points:
            lines.append(
                f"| {point.completion_count} | {point.elapsed_seconds:.1f}s | {point.observed_rps:.2f} | "
                f"{point.theoretical_rps:.2f} | {point.utilization_ratio:.1%} | `{ascii_bar(point.utilization_ratio)}` |"
            )
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def print_summary(console: Console, reports: list[ScenarioReport]) -> None:
    table = Table(title="Convergence Summary")
    table.add_column("Scenario")
    table.add_column("Service config")
    table.add_column("Steady-state")
    table.add_column("Final envelope")
    table.add_column("Observed")
    table.add_column("Utilization")
    table.add_column("Time to 90%")
    table.add_column("429s")

    for report in reports:
        table.add_row(
            report.scenario_name,
            f"{report.max_rpm} RPM / {report.max_concurrency} c / {report.latency_ms} ms",
            f"{report.steady_state_rps:.2f} req/s",
            f"{report.horizon_theoretical_rps:.2f} req/s",
            f"{report.final_observed_rps:.2f} req/s",
            f"{report.final_utilization_ratio:.1%}",
            format_seconds(report.time_to_90pct_seconds),
            str(report.total_429s),
        )

    console.print(table)
    for report in reports:
        console.print(f"\n[bold]{report.scenario_name}[/bold]")
        for point in report.points:
            console.print(
                f"{point.completion_count:>3} req  {point.observed_rps:>5.2f}/{point.theoretical_rps:>5.2f} req/s  "
                f"{point.utilization_ratio:>6.1%}  {ascii_bar(point.utilization_ratio)}"
            )


async def async_main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    console = Console()
    results_dir = Path(args.results_dir)

    reports = [
        await run_scenario(
            scenario,
            sample_count=args.samples,
            step=args.step,
            results_dir=results_dir,
        )
        for scenario in DEFAULT_SCENARIOS
    ]

    json_path, md_path = write_report(results_dir, reports)
    print_summary(console, reports)
    console.print(f"\nSaved JSON report to {json_path}")
    console.print(f"Saved Markdown report to {md_path}")


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
