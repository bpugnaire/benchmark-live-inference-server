from inference_service.limiter import RequestAdmissionLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def __call__(self) -> float:
        return self.now


async def test_rejects_when_concurrency_limit_is_reached() -> None:
    limiter = RequestAdmissionLimiter(
        max_requests_per_minute=60,
        max_concurrent_inflight=1,
    )

    first = await limiter.try_acquire()
    second = await limiter.try_acquire()

    assert first.admitted is True
    assert second.admitted is False
    assert second.reason == "concurrency"
    assert second.retry_after_seconds == 1


async def test_refills_tokens_and_reports_retry_after() -> None:
    clock = FakeClock()
    limiter = RequestAdmissionLimiter(
        max_requests_per_minute=2,
        max_concurrent_inflight=4,
        time_fn=clock,
    )

    first = await limiter.try_acquire()
    second = await limiter.try_acquire()
    third = await limiter.try_acquire()

    assert first.admitted is True
    assert second.admitted is True
    assert third.admitted is False
    assert third.reason == "rpm"
    assert third.retry_after_seconds == 30

    clock.advance(30)
    fourth = await limiter.try_acquire()

    assert fourth.admitted is True
