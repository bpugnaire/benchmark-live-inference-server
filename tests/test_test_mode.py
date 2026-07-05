import asyncio
from pathlib import Path

import pytest

from orchestrator.test_mode import DEFAULT_SCENARIOS, EXTENDED_SCENARIOS, SCENARIO_PROFILES, run_scenario, write_report


@pytest.mark.asyncio
async def test_test_mode_generates_convergence_points_and_report(tmp_path: Path) -> None:
    report = await run_scenario(
        DEFAULT_SCENARIOS[0],
        total_scenarios=1,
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


@pytest.mark.asyncio
async def test_balanced_scenario_reaches_near_steady_state_capacity(tmp_path: Path) -> None:
    report = await asyncio.wait_for(
        run_scenario(
            DEFAULT_SCENARIOS[1],
            total_scenarios=1,
            sample_count=60,
            step=10,
            results_dir=tmp_path,
        ),
        timeout=35,
    )

    assert report.steady_state_rps == pytest.approx(3.0, rel=1e-2)
    assert report.final_observed_rps >= 2.7


def test_extended_profile_contains_edge_case_scenarios() -> None:
    assert "extended" in SCENARIO_PROFILES
    assert len(EXTENDED_SCENARIOS) > len(DEFAULT_SCENARIOS)
    assert any(scenario.name == "low-rpm-high-concurrency" for scenario in EXTENDED_SCENARIOS)
    assert any(scenario.name == "rpm-cliff" for scenario in EXTENDED_SCENARIOS)
