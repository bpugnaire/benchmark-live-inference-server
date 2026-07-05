from pydantic import BaseModel, ConfigDict


class InferenceRequest(BaseModel):
    request_id: str
    benchmark_run_id: str
    row_id: str
    question: str


class InferenceResponse(BaseModel):
    request_id: str
    benchmark_run_id: str
    row_id: str
    answer: str
    model: str
    latency_ms: int


class ErrorResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    error: str
