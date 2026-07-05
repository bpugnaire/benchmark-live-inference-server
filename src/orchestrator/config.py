from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class OrchestratorSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    inference_base_url: str = Field(default="http://localhost:8000", alias="INFERENCE_BASE_URL")
    orch_request_timeout_seconds: float = Field(default=60.0, alias="ORCH_REQUEST_TIMEOUT_SECONDS")
    orch_max_retries_per_row: int = Field(default=20, alias="ORCH_MAX_RETRIES_PER_ROW", ge=1)
    orch_controller_tick_ms: int = Field(default=200, alias="ORCH_CONTROLLER_TICK_MS", ge=50)
    orch_results_dir: Path = Field(default=Path("results"), alias="ORCH_RESULTS_DIR")
    orch_metrics_window_seconds: int = Field(default=10, alias="ORCH_METRICS_WINDOW_SECONDS", ge=1)
    orch_initial_concurrency: int = Field(default=1, alias="ORCH_INITIAL_CONCURRENCY", ge=1)
    orch_initial_launch_interval_ms: int = Field(
        default=500,
        alias="ORCH_INITIAL_LAUNCH_INTERVAL_MS",
        ge=10,
    )
    orch_min_launch_interval_ms: int = Field(default=50, alias="ORCH_MIN_LAUNCH_INTERVAL_MS", ge=10)
    orch_max_launch_interval_ms: int = Field(default=5000, alias="ORCH_MAX_LAUNCH_INTERVAL_MS", ge=100)
