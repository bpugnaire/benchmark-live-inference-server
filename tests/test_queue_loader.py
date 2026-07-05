from pathlib import Path

from orchestrator.queue_loader import load_queue


def test_load_queue_resolves_csv_paths(tmp_path: Path) -> None:
    queue_path = tmp_path / "queue.jsonl"
    queue_path.write_text('{"benchmark_id":"run-1","csv_path":"bench.csv"}\n', encoding="utf-8")

    jobs = load_queue(queue_path)

    assert len(jobs) == 1
    assert jobs[0].benchmark_run_id == "run-1"
    assert jobs[0].csv_path == str((tmp_path / "bench.csv").resolve())
