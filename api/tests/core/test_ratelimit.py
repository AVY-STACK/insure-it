from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import Problem
from app.core.ratelimit import (
    InMemoryRateLimitStore,
    RateLimiter,
    account_key,
    enforce,
    ip_key,
)

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


def limiter(store: InMemoryRateLimitStore | None = None) -> RateLimiter:
    return RateLimiter(store or InMemoryRateLimitStore())


async def test_free_attempts_then_exponential_backoff_capped() -> None:
    rl = limiter()
    k = account_key("ACME", "a@b.in")
    for _ in range(5):
        await rl.failure(k, now=NOW)
        assert (await rl.check(k, now=NOW)).allowed
    waits = []
    for _ in range(12):
        await rl.failure(k, now=NOW)
        d = await rl.check(k, now=NOW)
        assert not d.allowed
        waits.append(d.retry_after_seconds)
    assert waits[:5] == [2, 4, 8, 16, 32]
    assert max(waits) == 900 and waits == sorted(waits)  # capped: never a permanent lock


async def test_wait_ends_and_decays() -> None:
    rl = limiter()
    k = ip_key("203.0.113.9")
    for _ in range(8):
        await rl.failure(k, now=NOW)
    assert not (await rl.check(k, now=NOW + timedelta(seconds=7))).allowed
    assert (await rl.check(k, now=NOW + timedelta(seconds=9))).allowed
    assert (await rl.check(k, now=NOW + timedelta(hours=2))).allowed
    await rl.failure(k, now=NOW + timedelta(hours=2))  # count restarts after a quiet hour
    assert (await rl.check(k, now=NOW + timedelta(hours=2))).allowed


async def test_ip_and_account_are_independent_and_longest_wait_wins() -> None:
    rl = limiter()
    ip, acct = ip_key("1.2.3.4"), account_key("ACME", "a@b.in")
    for _ in range(7):
        await rl.failure(acct, now=NOW)
    assert (await rl.check(ip, now=NOW)).allowed
    assert not (await rl.check(ip, acct, now=NOW)).allowed
    assert (await rl.check(ip, account_key("ACME", "other@b.in"), now=NOW)).allowed


async def test_success_resets_account() -> None:
    rl = limiter()
    k = account_key("ACME", "a@b.in")
    for _ in range(9):
        await rl.failure(k, now=NOW)
    await rl.success(k)
    assert (await rl.check(k, now=NOW)).allowed


async def test_concurrent_failures_are_all_counted() -> None:
    import asyncio

    store = InMemoryRateLimitStore()
    rl = limiter(store)
    await asyncio.gather(*(rl.failure("k", now=NOW) for _ in range(20)))
    row = await store.get("k")
    assert row is not None and row.failures == 20


def test_keys_hold_no_personal_data_and_normalise() -> None:
    k = account_key("acme", " A@B.in ")
    assert "a@b.in" not in k.lower() and "ACME" not in k
    assert k == account_key("ACME", "a@b.in") != account_key("OTHER", "a@b.in")
    assert "203.0.113.9" not in ip_key("203.0.113.9")


async def test_enforce_raises_429_with_retry_after() -> None:
    rl = limiter()
    for _ in range(7):
        await rl.failure("k", now=NOW)
    with pytest.raises(Problem) as e:
        enforce(await rl.check("k", now=NOW))
    assert e.value.status == 429 and e.value.headers == {"Retry-After": "4"}
    enforce(await rl.check("other", now=NOW))


async def test_no_wait_when_the_failure_was_a_moment_ago_but_the_delay_is_zero() -> None:
    """Regression: a free attempt must not be rounded up into a one-second wait."""
    rl = limiter()
    await rl.failure("k", now=NOW)
    assert (await rl.check("k", now=NOW + timedelta(milliseconds=3))).allowed
