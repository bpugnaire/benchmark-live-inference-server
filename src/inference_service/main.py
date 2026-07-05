from __future__ import annotations

import argparse

import uvicorn

from inference_service.app import create_app
from inference_service.config import InferenceServiceSettings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the rate-limited inference service.")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--max-rpm", type=int, default=None)
    parser.add_argument("--max-concurrency", type=int, default=None)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    settings = InferenceServiceSettings()
    if args.host is not None:
        settings.service_host = args.host
    if args.port is not None:
        settings.service_port = args.port
    if args.max_rpm is not None:
        settings.service_max_rpm = args.max_rpm
    if args.max_concurrency is not None:
        settings.service_max_concurrency = args.max_concurrency

    app = create_app(settings)
    uvicorn.run(
        app,
        host=settings.service_host,
        port=settings.service_port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
