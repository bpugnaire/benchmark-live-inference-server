from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass
from typing import Literal


LimiterReason = Literal["concurrency", "rpm"]


@dataclass(slots=True)
class AdmissionResult:
    admitted: bool
    retry_after_seconds: int | None = None
    reason: LimiterReason | None = None


class RequestAdmissionLimiter:
    def __init__(
        self,
        *,
        max_requests_per_minute: int,
        max_concurrent_inflight: int,
        time_fn: callable | None = None,
    ) -> None:
        self.max_requests_per_minute = max_requests_per_minute
        self.max_concurrent_inflight = max_concurrent_inflight
        self._time_fn = time_fn or time.monotonic
        self._lock = asyncio.Lock()
        self._inflight = 0
        self._capacity = float(max_requests_per_minute)
        self._tokens = float(max_requests_per_minute)
        self._refill_rate = max_requests_per_minute / 60.0
        self._last_refill_at = self._time_fn()

    @property
    def inflight(self) -> int:
        return self._inflight

    async def try_acquire(self) -> AdmissionResult:
        async with self._lock:
            self._refill_tokens()

            if self._inflight >= self.max_concurrent_inflight:
                return AdmissionResult(
                    admitted=False,
                    retry_after_seconds=1,
                    reason="concurrency",
                )

            if self._tokens < 1.0:
                missing_tokens = 1.0 - self._tokens
                wait_seconds = max(1, math.ceil(missing_tokens / self._refill_rate))
                return AdmissionResult(
                    admitted=False,
                    retry_after_seconds=wait_seconds,
                    reason="rpm",
                )

            self._tokens -= 1.0
            self._inflight += 1
            return AdmissionResult(admitted=True)

    async def release(self) -> None:
        async with self._lock:
            if self._inflight > 0:
                self._inflight -= 1

    def _refill_tokens(self) -> None:
        now = self._time_fn()
        elapsed = max(0.0, now - self._last_refill_at)
        if elapsed == 0:
            return

        self._tokens = min(self._capacity, self._tokens + (elapsed * self._refill_rate))
        self._last_refill_at = now
