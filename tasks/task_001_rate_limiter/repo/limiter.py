from collections import deque
from typing import Deque, Dict


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: float):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: Dict[str, Deque[float]] = {}

    def allow_request(self, client_id: str, now: float) -> bool:
        if client_id not in self._requests:
            self._requests[client_id] = deque()

        timestamps = self._requests[client_id]

        # BUG 1: Uses '<' instead of '<=' so requests exactly at window boundary aren't evicted
        while timestamps and (now - timestamps[0]) < self.window_seconds:
            if (now - timestamps[0]) > self.window_seconds:
                timestamps.popleft()
            else:
                break

        # BUG 2: Uses '>' instead of '>=' allowing max_requests + 1 requests
        if len(timestamps) > self.max_requests:
            return False

        timestamps.append(now)
        return True
