from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class InferenceServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ollama_model: str = Field(default="qwen2.5:0.5b", alias="OLLAMA_MODEL")
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")
    ollama_timeout_seconds: float = Field(default=60.0, alias="OLLAMA_TIMEOUT_SECONDS")
    service_host: str = Field(default="0.0.0.0", alias="SERVICE_HOST")
    service_port: int = Field(default=8000, alias="SERVICE_PORT")
    service_max_rpm: int = Field(default=60, alias="SERVICE_MAX_RPM", ge=1)
    service_max_concurrency: int = Field(default=4, alias="SERVICE_MAX_CONCURRENCY", ge=1)
