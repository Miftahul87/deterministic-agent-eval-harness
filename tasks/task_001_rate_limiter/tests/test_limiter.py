import unittest
from limiter import SlidingWindowRateLimiter


class TestSlidingWindowRateLimiter(unittest.TestCase):
    def test_enforces_exact_max_requests(self):
        rl = SlidingWindowRateLimiter(max_requests=3, window_seconds=10.0)
        self.assertTrue(rl.allow_request("user_1", 1.0))
        self.assertTrue(rl.allow_request("user_1", 2.0))
        self.assertTrue(rl.allow_request("user_1", 3.0))
        # 4th request inside window must be rejected
        self.assertFalse(rl.allow_request("user_1", 4.0))

    def test_evicts_expired_timestamps_at_exact_boundary(self):
        rl = SlidingWindowRateLimiter(max_requests=2, window_seconds=5.0)
        self.assertTrue(rl.allow_request("user_1", 10.0))
        self.assertTrue(rl.allow_request("user_1", 12.0))
        self.assertFalse(rl.allow_request("user_1", 14.0))
        # At t=15.0, request at t=10.0 is exactly 5.0s old and must expire
        self.assertTrue(rl.allow_request("user_1", 15.0))


if __name__ == "__main__":
    unittest.main()
