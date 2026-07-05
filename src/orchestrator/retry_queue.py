from __future__ import annotations

import heapq
from typing import Iterable

from orchestrator.task_models import InferenceTask


class RetryQueue:
    def __init__(self) -> None:
        self._heap: list[tuple[float, int, InferenceTask]] = []
        self._sequence = 0

    def push(self, task: InferenceTask) -> None:
        self._sequence += 1
        heapq.heappush(self._heap, (task.next_eligible_at, self._sequence, task))

    def pop_ready(self, now: float) -> Iterable[InferenceTask]:
        while self._heap and self._heap[0][0] <= now:
            yield heapq.heappop(self._heap)[2]

    def __len__(self) -> int:
        return len(self._heap)
