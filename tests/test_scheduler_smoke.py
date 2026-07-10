from pathlib import Path

import pytest
from httpx import ASGITransport
from rich.console import Console

from inference_service.app import create_app
from inference_service.config import InferenceServiceSettings
from orchestrator.config import OrchestratorSettings
from orchestrator.inference_client import InferenceServiceClient
from orchestrator.scheduler import AdaptiveScheduler
from orchestrator.task_models import InferenceTask


class FakeOllamaClient:
    async def generate_answer(self, question: str) -> str:
        if "capital" in question.lower():
            return "Paris"
        return "Mars"

    async def aclose(self) -> None:
        return None


class NeverCalledClient:
    async def infer(self, **_: object) -> None:
        raise AssertionError("dispatch test should not execute created tasks")

    async def aclose(self) -> None:
        return None


@pytest.mark.asyncio
async def test_scheduler_completes_all_rows_with_retries(tmp_path: Path) -> None:
    service_settings = InferenceServiceSettings(
        SERVICE_MAX_RPM=120,
        SERVICE_MAX_CONCURRENCY=1,
    )
    app = create_app(service_settings, ollama_client=FakeOllamaClient())
    client = InferenceServiceClient(
        base_url="http://testserver",
        timeout_seconds=5,
        transport=ASGITransport(app=app),
    )
    orchestrator_settings = OrchestratorSettings(
        ORCH_MAX_RETRIES_PER_ROW=5,
        ORCH_CONTROLLER_TICK_MS=50,
        ORCH_INITIAL_LAUNCH_INTERVAL_MS=20,
        ORCH_MIN_LAUNCH_INTERVAL_MS=10,
        ORCH_RESULTS_DIR=tmp_path,
    )
    tasks = [
        InferenceTask(
            task_id="run-1:1",
            benchmark_run_id="run-1",
            row_id="1",
            question="What is the capital of France?",
            expected_answer="Paris",
        ),
        InferenceTask(
            task_id="run-1:2",
            benchmark_run_id="run-1",
            row_id="2",
            question="Which planet is known as the Red Planet?",
            expected_answer="Mars",
        ),
    ]

    scheduler = AdaptiveScheduler(
        tasks=tasks,
        client=client,
        settings=orchestrator_settings,
        console=Console(file=open(tmp_path / "console.txt", "w", encoding="utf-8"), force_terminal=False),
    )

    result = await scheduler.run()

    assert result.final_snapshot.completed_rows == 2
    assert result.final_snapshot.successful_rows == 2
    assert result.final_snapshot.permanent_failures == 0
    assert len(result.task_results) == 2


@pytest.mark.asyncio
async def test_scheduler_recovers_from_a_single_rate_limit_without_getting_stuck(tmp_path: Path) -> None:
    class SlowFakeOllamaClient:
        async def generate_answer(self, question: str) -> str:
            import asyncio

            await asyncio.sleep(0.2)
            if "capital" in question.lower():
                return "Paris"
            return "Mars"

        async def aclose(self) -> None:
            return None

    service_settings = InferenceServiceSettings(
        SERVICE_MAX_RPM=600,
        SERVICE_MAX_CONCURRENCY=1,
    )
    app = create_app(service_settings, ollama_client=SlowFakeOllamaClient())
    client = InferenceServiceClient(
        base_url="http://testserver",
        timeout_seconds=5,
        transport=ASGITransport(app=app),
    )
    orchestrator_settings = OrchestratorSettings(
        ORCH_MAX_RETRIES_PER_ROW=5,
        ORCH_CONTROLLER_TICK_MS=50,
        ORCH_INITIAL_CONCURRENCY=2,
        ORCH_INITIAL_LAUNCH_INTERVAL_MS=10,
        ORCH_MIN_LAUNCH_INTERVAL_MS=10,
        ORCH_MAX_LAUNCH_INTERVAL_MS=5000,
        ORCH_RESULTS_DIR=tmp_path,
    )
    tasks = [
        InferenceTask(
            task_id=f"run-1:{index}",
            benchmark_run_id="run-1",
            row_id=str(index),
            question="What is the capital of France?" if index % 2 else "Which planet is known as the Red Planet?",
            expected_answer="Paris" if index % 2 else "Mars",
        )
        for index in range(1, 9)
    ]

    scheduler = AdaptiveScheduler(
        tasks=tasks,
        client=client,
        settings=orchestrator_settings,
        console=Console(file=open(tmp_path / "console-recovery.txt", "w", encoding="utf-8"), force_terminal=False),
    )

    result = await scheduler.run()

    assert result.final_snapshot.completed_rows == 8
    assert result.final_snapshot.successful_rows == 8
    assert result.final_snapshot.total_429s >= 1
    assert result.final_snapshot.launch_interval_ms < 2000


@pytest.mark.asyncio
async def test_dispatch_uses_accumulated_launch_intervals(tmp_path: Path) -> None:
    orchestrator_settings = OrchestratorSettings(
        ORCH_INITIAL_CONCURRENCY=10,
        ORCH_INITIAL_LAUNCH_INTERVAL_MS=50,
        ORCH_RESULTS_DIR=tmp_path,
    )
    tasks = [
        InferenceTask(
            task_id=f"run-1:{index}",
            benchmark_run_id="run-1",
            row_id=str(index),
            question="What is the capital of France?",
            expected_answer="Paris",
        )
        for index in range(1, 10)
    ]
    scheduler = AdaptiveScheduler(
        tasks=tasks,
        client=NeverCalledClient(),  # type: ignore[arg-type]
        settings=orchestrator_settings,
        console=Console(file=open(tmp_path / "console-dispatch.txt", "w", encoding="utf-8"), force_terminal=False),
    )
    scheduler._last_launch_at = 100.0  # type: ignore[attr-defined]

    await scheduler._dispatch_ready_tasks(100.2)  # type: ignore[attr-defined]

    assert len(scheduler._inflight) == 4  # type: ignore[attr-defined]
    assert len(scheduler._ready_queue) == 5  # type: ignore[attr-defined]

    for task in scheduler._inflight.values():  # type: ignore[attr-defined]
        task.cancel()
