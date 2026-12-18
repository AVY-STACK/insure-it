"""Rate limiting with exponential backoff and no lockout, per IP and per account.

Both API tasks must see the same counters, so state lives behind `RateLimitStore`. The in-memory store is
for tests and single-process use only. A PostgreSQL store needs this table (no tenant columns, because the
caller is not signed in yet; it still needs ENABLE + FORCE RLS with a permissive policy for app_user, and a
purge job deleting rows whose last_failure_at is older than the decay window):

    rate_limit_counters(key text PRIMARY KEY, failures integer NOT NULL, last_failure_at timestamptz NOT NULL)

`record_failure` must be one atomic statement:

    INSERT INTO rate_limit_counters (key, failures, last_failure_at) VALUES (:k, 1, :now)
    ON CONFLICT (key) DO UPDATE SET
      failures = CASE WHEN rate_limit_counters.last_failure_at < :now - :decay THEN 1
                      ELSE rate_limit_counters.failures + 1 END,
      last_failure_at = :now
    RETURNING failures, last_failure_at

Keys are HMACs, so the table holds no IP address or email."""

import asyncio
import hashlib
import hmac
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from app.core.config import Settings, get_settings
from app.core.errors import Problem


@dataclass(frozen=True, slots=True)
class Attempts:
    failures: int
    last_failure_at: datetime


class RateLimitStore(Protocol):
    async def get(self, key: str) -> Attempts | None: ...
    async def record_failure(self, key: str, now: datetime, decay: timedelta) -> Attempts:
        """Atomically add one failure; start again from one if the last failure is older than `decay`."""
        ...

    async def reset(self, key: str) -> None: ...


class InMemoryRateLimitStore:
    def __init__(self) -> None:
        self._rows: dict[str, Attempts] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Attempts | None:
        return self._rows.get(key)

    async def record_failure(self, key: str, now: datetime, decay: timedelta) -> Attempts:
        async with self._lock:
            old = self._rows.get(key)
            count = 1 if old is None or old.last_failure_at < now - decay else old.failures + 1
            self._rows[key] = row = Attempts(count, now)
            return row

    async def reset(self, key: str) -> None:
        self._rows.pop(key, None)


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    retry_after_seconds: int = 0


def _key(kind: str, value: str, settings: Settings | None) -> str:
    secret = (settings or get_settings()).hmac_secret.get_secret_value().encode()
    return f"{kind}:" + hmac.new(secret, f"rl:{kind}:{value}".encode(), hashlib.sha256).hexdigest()


def ip_key(ip: str | None, *, settings: Settings | None = None) -> str:
    return _key("ip", ip or "unknown", settings)


def account_key(scope: str, identifier: str, *, settings: Settings | None = None) -> str:
    """`scope` is the company or group alias (or "platform"); `identifier` is the e-mail address."""
    return _key("acct", f"{scope.upper()}|{identifier.strip().lower()}", settings)


class RateLimiter:
    """Delay after failure n is base * 2**(n - free_attempts), capped. It never becomes a lockout: the
    cap bounds the wait, and the count decays after a quiet period. A correct password inside the delay
    is also refused, otherwise the delay would not slow guessing. Count TOTP and recovery-code failures
    on the account key too."""

    def __init__(
        self,
        store: RateLimitStore,
        *,
        free_attempts: int = 5,
        base_seconds: int = 2,
        cap_seconds: int = 900,
        decay: timedelta = timedelta(hours=1),
    ) -> None:
        self._store, self._free, self._base, self._cap, self._decay = (
            store,
            free_attempts,
            base_seconds,
            cap_seconds,
            decay,
        )

    def delay_for(self, failures: int) -> int:
        if failures <= self._free:
            return 0
        return min(self._cap, self._base * 2 ** min(failures - self._free - 1, 30))

    async def check(self, *keys: str, now: datetime | None = None) -> Decision:
        """Allowed only if every key is outside its delay. Returns the longest remaining wait."""
        at = now or datetime.now(UTC)
        wait = 0
        for key in keys:
            row = await self._store.get(key)
            if row is None or row.last_failure_at < at - self._decay:
                continue
            remaining = (
                row.last_failure_at + timedelta(seconds=self.delay_for(row.failures)) - at
            ).total_seconds()
            if remaining > 0:
                wait = max(wait, math.ceil(remaining))
        return Decision(allowed=wait <= 0, retry_after_seconds=max(wait, 0))

    async def failure(self, *keys: str, now: datetime | None = None) -> None:
        at = now or datetime.now(UTC)
        for key in keys:
            await self._store.record_failure(key, at, self._decay)

    async def success(self, *keys: str) -> None:
        """Clear the account counter after a full successful sign-in. Do not clear the IP key."""
        for key in keys:
            await self._store.reset(key)


def enforce(decision: Decision) -> None:
    if not decision.allowed:
        raise Problem(
            429,
            "rate_limited",
            "Too many attempts. Try again later.",
            headers={"Retry-After": str(max(decision.retry_after_seconds, 1))},
        )
