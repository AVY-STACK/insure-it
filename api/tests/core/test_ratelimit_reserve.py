"""Finding 9: reserve-before-check rate limiting. Each case runs on the in-memory and the PostgreSQL store."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.core.ratelimit import InMemoryRateLimitStore, RateLimiter, RateLimitStore
from app.core.stores import PgRateLimitStore

NOW = datetime(2026, 12, 18, 10, 0, 0, tzinfo=UTC)


@pytest.fixture(params=["memory", "postgres"])
def limiter(request: pytest.FixtureRequest) -> RateLimiter:
    store: RateLimitStore = InMemoryRateLimitStore() if request.param == "memory" else PgRateLimitStore()
    return RateLimiter(store)


def ident() -> tuple[str, str]:
    return f"ACME{uuid4().hex[:4]}", f"{uuid4().hex[:8]}@acme.example"


async def test_attacker_cannot_lock_the_owner_out(limiter: RateLimiter) -> None:
    """Old design: 0 of 420 correct passwords allowed while attacked. The attacker's failures are keyed to
    the attacker's address, so the owner on another address is never slowed."""
    scope, email = ident()
    attacker_through = 0
    owner_allowed = 0
    for i in range(420):
        at = NOW + timedelta(seconds=i)
        if (await limiter.reserve_signin(scope, email, "203.0.113.9", now=at)).allowed:
            attacker_through += 1  # a wrong guess
            await limiter.signin_failed(scope, email, "203.0.113.9", now=at)
        d = await limiter.reserve_signin(scope, email, "198.51.100.7", now=at)
        if d.allowed:
            owner_allowed += 1
            await limiter.signin_succeeded(scope, email, "198.51.100.7")
    assert owner_allowed == 420
    # The attacker gets 5 free guesses, then the doubling delay (capped at 900 s) applies.
    assert attacker_through < 15


async def test_shared_office_address_is_not_punished(limiter: RateLimiter) -> None:
    """Old design: more than 5 failures from one address delayed everyone behind it. 40 people each mistype
    their password 3 times from one office address: 120 attempts, all allowed."""
    ip = f"192.0.2.{uuid4().int % 250}"
    blocked = 0
    for n in range(40):
        scope, email = ident()
        for k in range(3):
            at = NOW + timedelta(seconds=n * 3 + k)
            if not (await limiter.reserve_signin(scope, email, ip, now=at)).allowed:
                blocked += 1
            await limiter.signin_failed(scope, email, ip, now=at)
    assert blocked == 0


async def test_ip_wide_flood_is_still_stopped(limiter: RateLimiter) -> None:
    ip = f"192.0.2.{uuid4().int % 250}"
    results = []
    for _ in range(320):  # one address spraying 320 different accounts in one instant, all wrong
        scope, email = ident()
        d = await limiter.reserve_signin(scope, email, ip, now=NOW)
        results.append(d.allowed)
        if d.allowed:
            await limiter.signin_failed(scope, email, ip, now=NOW)
    assert results.count(True) == 300
    later = await limiter.reserve_signin(*ident(), ip, now=NOW + timedelta(minutes=11))
    assert later.allowed  # the window passed


async def test_parallel_guesses_cannot_slip_through(limiter: RateLimiter) -> None:
    """Old design: check, then guess, then count: 500 parallel guesses all passed the check. Now the attempt
    is counted atomically first, so only the free attempts get through at one instant."""
    scope, email = ident()
    out = await asyncio.gather(
        *(limiter.reserve_signin(scope, email, "203.0.113.50", now=NOW) for _ in range(500))
    )
    assert sum(d.allowed for d in out) == RateLimiter.PAIR_FREE
    assert all(d.retry_after_seconds >= 1 for d in out if not d.allowed)


async def test_denied_attempts_do_not_extend_the_wait(limiter: RateLimiter) -> None:
    scope, email = ident()
    for _ in range(6):
        await limiter.reserve_signin(scope, email, "203.0.113.60", now=NOW)
    first = await limiter.reserve_signin(scope, email, "203.0.113.60", now=NOW)
    for _ in range(50):
        await limiter.reserve_signin(scope, email, "203.0.113.60", now=NOW)
    again = await limiter.reserve_signin(scope, email, "203.0.113.60", now=NOW)
    assert not first.allowed and first.retry_after_seconds == again.retry_after_seconds
    assert (
        await limiter.reserve_signin(scope, email, "203.0.113.60", now=NOW + timedelta(seconds=10))
    ).allowed


async def test_forgot_password_does_not_use_up_sign_in_allowance(limiter: RateLimiter) -> None:
    scope, email = ident()
    ip = "203.0.113.70"
    for _ in range(20):
        assert (await limiter.reserve_forgot(ip, now=NOW)).allowed
    assert not (await limiter.reserve_forgot(ip, now=NOW)).allowed
    for i in range(5):  # the owner can still sign in with all five free attempts
        assert (await limiter.reserve_signin(scope, email, ip, now=NOW + timedelta(seconds=i))).allowed


async def test_many_addresses_cannot_lock_an_account_out(limiter: RateLimiter) -> None:
    """A botnet failing against one account from many addresses never blocks the owner's own address."""
    scope, email = ident()
    for n in range(40):
        ip = f"203.0.113.{n + 100}"
        for _ in range(6):
            await limiter.reserve_signin(scope, email, ip, now=NOW)
            await limiter.signin_failed(scope, email, ip, now=NOW)
    assert (await limiter.reserve_signin(scope, email, "198.51.100.5", now=NOW)).allowed


async def test_forgot_mail_cap_is_per_account_and_silent(limiter: RateLimiter) -> None:
    scope, email = ident()
    sent = [await limiter.forgot_mail_allowed(scope, email, now=NOW) for _ in range(7)]
    assert sent == [True] * 5 + [False] * 2
    assert await limiter.forgot_mail_allowed(scope, email, now=NOW + timedelta(hours=1, seconds=1))
