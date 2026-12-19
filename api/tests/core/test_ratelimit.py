"""Pure parts of the limiter: backoff arithmetic, the decision function, keys, 429. The reserve behaviour
(victim lockout, shared office, parallel guesses) is in test_ratelimit_reserve.py."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import Problem
from app.core.ratelimit import (
    Attempts,
    InMemoryRateLimitStore,
    RateLimiter,
    Rule,
    backoff_delay,
    enforce,
    plan,
)

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


def test_backoff_delay_free_attempts_then_doubling_with_a_cap() -> None:
    assert [backoff_delay(n, 5, 2, 900) for n in (0, 4)] == [0, 0]
    assert [backoff_delay(n, 5, 2, 900) for n in (5, 6, 7, 8)] == [2, 4, 8, 16]
    assert backoff_delay(40, 5, 2, 900) == 900  # the cap bounds every wait: no lockout


def test_plan_backoff_waits_from_the_last_attempt_and_decays() -> None:
    rule = Rule("k", "backoff", HOUR, free=5, base=2, cap=900)
    rows = {"k": Attempts(7, NOW)}  # delay after 7 attempts is 8 s
    assert plan(rows, [rule], NOW).retry_after_seconds == 8
    assert plan(rows, [rule], NOW + timedelta(seconds=8)).allowed
    assert plan(rows, [rule], NOW + timedelta(hours=2)).allowed  # decayed
    assert plan({}, [rule], NOW).allowed


def test_plan_window_blocks_until_the_bucket_ends_and_longest_wait_wins() -> None:
    end = NOW + timedelta(minutes=4)
    win = Rule("w", "window", HOUR, limit=3, window_end=end)
    back = Rule("b", "backoff", HOUR, free=0, base=2, cap=900)
    rows = {"w": Attempts(3, NOW), "b": Attempts(1, NOW)}
    d = plan(rows, [win, back], NOW)
    assert not d.allowed and d.retry_after_seconds == 240
    assert plan({"w": Attempts(2, NOW)}, [win], NOW).allowed


async def test_a_free_attempt_is_not_rounded_into_a_wait() -> None:
    """Regression: a moment after an allowed attempt the next free one is still allowed."""
    rl = RateLimiter(InMemoryRateLimitStore())
    assert (await rl.reserve_signin("A", "a@b.in", "1.2.3.4", now=NOW)).allowed
    assert (await rl.reserve_signin("A", "a@b.in", "1.2.3.4", now=NOW + timedelta(milliseconds=3))).allowed


async def test_keys_hold_no_personal_data() -> None:
    store = InMemoryRateLimitStore()
    rl = RateLimiter(store)
    await rl.reserve_signin("ACME", " A@B.in ", "203.0.113.9", now=NOW)
    await rl.signin_failed("ACME", " A@B.in ", "203.0.113.9", now=NOW)
    for key in store._rows:
        assert "a@b.in" not in key.lower() and "203.0.113.9" not in key and "ACME" not in key


async def test_enforce_raises_429_with_retry_after() -> None:
    rl = RateLimiter(InMemoryRateLimitStore())
    for _ in range(5):
        await rl.reserve_signin("A", "a@b.in", "1.2.3.4", now=NOW)
    with pytest.raises(Problem) as e:
        enforce(await rl.reserve_signin("A", "a@b.in", "1.2.3.4", now=NOW))
    assert e.value.status == 429 and e.value.headers == {"Retry-After": "2"}
    enforce(await rl.reserve_signin("A", "a@b.in", "5.6.7.8", now=NOW))  # another address is unaffected
