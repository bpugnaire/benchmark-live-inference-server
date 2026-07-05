from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime

from rich.console import Console

from orchestrator.benchmark_loader import expand_benchmark_job
from orchestrator.config import OrchestratorSettings
from orchestrator.inference_client import InferenceServiceClient
from orchestrator.queue_loader import load_queue
from orchestrator.reporter import write_results
from orchestrator.scheduler import AdaptiveScheduler


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the adaptive benchmark orchestrator.")
    parser.add_argument("--queue", default="queue.jsonl")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--results-dir", default=None)
    parser.add_argument("--max-retries-per-row", type=int, default=None)
    return parser


async def async_main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    console = Console()

    settings = OrchestratorSettings()
    if args.base_url is not None:
        settings.inference_base_url = args.base_url
    if args.results_dir is not None:
        settings.orch_results_dir = args.results_dir
    if args.max_retries_per_row is not None:
        settings.orch_max_retries_per_row = args.max_retries_per_row

    jobs = load_queue(args.queue)
    tasks = [task for job in jobs for task in expand_benchmark_job(job)]

    client = InferenceServiceClient(
        base_url=settings.inference_base_url,
        timeout_seconds=settings.orch_request_timeout_seconds,
    )
    scheduler = AdaptiveScheduler(tasks=tasks, client=client, settings=settings, console=console)

    started_at = datetime.now(UTC)
    run_result = await scheduler.run()
    finished_at = datetime.now(UTC)
    results_path = write_results(
        results_dir=settings.orch_results_dir,
        service_base_url=settings.inference_base_url,
        started_at=started_at,
        finished_at=finished_at,
        metrics_snapshot=run_result.final_snapshot,
        task_results=run_result.task_results,
    )
    console.print(f"Results written to {results_path}")


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
