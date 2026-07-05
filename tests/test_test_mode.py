from pathlib import Path

import pytest

from orchestrator.test_mode import DEFAULT_SCENARIOS, run_scenario, write_report


@pytest.mark.asyncio
async def test_test_mode_generates_convergence_points_and_report(tmp_path: Path) -> None:
    report = await run_scenario(
        DEFAULT_SCENARIOS[0],
        sample_count=20,
        step=5,
        results_dir=tmp_path,
    )

    assert report.steady_state_rps > 0
    assert report.horizon_theoretical_rps > 0
    assert report.final_observed_rps > 0
    assert report.points
    assert report.points[-1].completion_count == 20

    json_path, md_path = write_report(tmp_path, [report])

    assert json_path.exists()
    assert md_path.exists()
    assert "Convergence Report" in md_path.read_text(encoding="utf-8")
