import pytest

from app.ratelimit import RateLimiter, client_key


class FakeClock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_allows_up_to_limit_then_blocks():
    limiter = RateLimiter(3, 60, clock=FakeClock())
    assert [limiter.allow("ip") for _ in range(4)] == [True, True, True, False]


def test_window_slides():
    clock = FakeClock()
    limiter = RateLimiter(2, 60, clock=clock)
    limiter.allow("ip")
    clock.t += 30
    limiter.allow("ip")
    assert limiter.allow("ip") is False
    clock.t += 30  # first hit is now exactly 60s old -> expired
    assert limiter.allow("ip") is True
    assert limiter.allow("ip") is False


def test_clients_are_independent():
    limiter = RateLimiter(1, 60, clock=FakeClock())
    assert limiter.allow("a") and limiter.allow("b")
    assert not limiter.allow("a")


def test_blocked_requests_do_not_extend_the_wait():
    clock = FakeClock()
    limiter = RateLimiter(1, 60, clock=clock)
    limiter.allow("ip")
    for _ in range(5):
        clock.t += 10
        assert limiter.allow("ip") is False
    clock.t += 10  # 60s after the only accepted hit
    assert limiter.allow("ip") is True


def test_retry_after():
    clock = FakeClock()
    limiter = RateLimiter(1, 60, clock=clock)
    assert limiter.retry_after("ip") == 0
    limiter.allow("ip")
    clock.t += 45
    assert 1 <= limiter.retry_after("ip") <= 16


def test_invalid_limit():
    with pytest.raises(ValueError):
        RateLimiter(0)


def test_idle_clients_are_evicted_to_bound_memory():
    clock = FakeClock()
    limiter = RateLimiter(5, 60, clock=clock)
    for i in range(10_001):
        limiter.allow(f"old-{i}")
    clock.t += 120
    limiter.allow("new")
    assert set(limiter._hits) == {"new"}


@pytest.mark.parametrize(
    "header, peer, expected",
    [
        (None, "10.0.0.1", "10.0.0.1"),
        ("203.0.113.5", "10.0.0.1", "203.0.113.5"),
        ("1.1.1.1, 203.0.113.5", "10.0.0.1", "203.0.113.5"),  # forged first entry ignored
        ("  ", "10.0.0.1", "10.0.0.1"),
        (None, None, "unknown"),
    ],
)
def test_client_key(header, peer, expected):
    assert client_key(header, peer) == expected
