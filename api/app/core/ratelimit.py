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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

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

    async def reserve(self, rules: "Sequence[Rule]", now: datetime) -> "Decision":
        """Atomically: look at every rule's counter, and only if all allow the attempt, count it on all.
        Concurrent callers on the same key see each other's reservation (no check-then-act gap)."""
        ...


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

    async def reserve(self, rules: "Sequence[Rule]", now: datetime) -> "Decision":
        async with self._lock:
            decision = plan({r.key: self._rows.get(r.key) for r in rules}, rules, now)
            if decision.allowed:
                for r in (r for r in rules if r.counted_on_reserve):
                    old = self._rows.get(r.key)
                    count = 1 if old is None or old.last_failure_at < now - r.decay else old.failures + 1
                    self._rows[r.key] = Attempts(count, now)
            return decision


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    retry_after_seconds: int = 0


@dataclass(frozen=True, slots=True)
class Rule:
    """One counter an attempt must pass. `backoff`: after `free` attempts each next one waits
    base * 2**n seconds (capped), measured from the previous attempt. `window`: at most `limit` attempts
    until the end of a fixed time bucket (the key already names the bucket)."""

    key: str
    kind: Literal["backoff", "window"]
    decay: timedelta
    free: int = 0
    base: int = 2
    cap: int = 900
    limit: int = 0
    window_end: datetime | None = None
    counted_on_reserve: bool = True  # False: only read when reserving; the caller records real failures


def backoff_delay(failures: int, free: int, base: int, cap: int) -> int:
    """Wait after `failures` attempts: none while under `free`, then base, 2*base ... up to `cap`."""
    if failures < free:
        return 0
    return min(cap, base * 2 ** min(failures - free, 30))


def plan(rows: Mapping[str, "Attempts | None"], rules: Sequence[Rule], now: datetime) -> "Decision":
    """Pure decision from the current counters: the longest wait over all rules, or allowed."""
    wait = 0.0
    for r in rules:
        row = rows.get(r.key)
        if row is None or row.last_failure_at < now - r.decay:
            continue
        if r.kind == "window":
            if row.failures >= r.limit and r.window_end is not None:
                wait = max(wait, (r.window_end - now).total_seconds())
        else:
            due = row.last_failure_at + timedelta(seconds=backoff_delay(row.failures, r.free, r.base, r.cap))
            wait = max(wait, (due - now).total_seconds())
    return Decision(allowed=wait <= 0, retry_after_seconds=max(math.ceil(wait), 0))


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

    # ---- reserve-before-check API (findings 9) -------------------------------------------------------
    # Three counters per sign-in: a backoff per (account, IP) pair, so an attacker's failures never slow the
    # real owner on another address; and two loose fixed-window caps, per account and per IP, that only stop
    # floods (a shared office stays well below them). The attempt is counted atomically BEFORE the password
    # is checked, so parallel guesses cannot all slip through a check-then-act gap. A correct sign-in clears
    # only the pair counter. Forgot-password has its own counters and never uses sign-in allowance.

    PAIR_FREE = 5
    IP_WINDOW = (timedelta(minutes=10), 300)
    ACCOUNT_WINDOW = (timedelta(minutes=15), 100)
    FORGOT_IP = (timedelta(minutes=10), 20)
    FORGOT_ACCOUNT = (timedelta(hours=1), 5)

    def _window(
        self, kind: str, value: str, spec: tuple[timedelta, int], at: datetime, settings: Settings | None,
        *, counted: bool = False,
    ) -> Rule:  # fmt: skip
        size = int(spec[0].total_seconds())
        bucket = int(at.timestamp()) // size
        end = datetime.fromtimestamp((bucket + 1) * size, UTC)
        return Rule(
            _key(f"{kind}{bucket}", value, settings), "window", spec[0], limit=spec[1], window_end=end,
            counted_on_reserve=counted,
        )  # fmt: skip

    def signin_rules(self, scope: str, email: str, ip: str | None, at: datetime) -> list[Rule]:
        who = f"{scope.upper()}|{email.strip().lower()}"
        return [
            Rule(
                _key("pair", f"{who}|{ip or 'unknown'}", None),
                "backoff",
                self._decay,
                free=self.PAIR_FREE,
                base=self._base,
                cap=self._cap,
            ),
            self._window("accw", who, self.ACCOUNT_WINDOW, at, None),
            self._window("ipw", ip or "unknown", self.IP_WINDOW, at, None),
        ]

    async def reserve_signin(
        self, scope: str, email: str, ip: str | None, *, now: datetime | None = None
    ) -> Decision:
        at = now or datetime.now(UTC)
        return await self._store.reserve(self.signin_rules(scope, email, ip, at), at)

    async def signin_failed(
        self, scope: str, email: str, ip: str | None, *, now: datetime | None = None
    ) -> None:
        """A wrong password or code: count it on the loose account-wide and IP-wide windows. Only failures
        count there, so a shared office and the real owner are not slowed by their own good sign-ins."""
        at = now or datetime.now(UTC)
        for r in self.signin_rules(scope, email, ip, at)[1:]:
            await self._store.record_failure(r.key, at, r.decay)

    async def signin_succeeded(self, scope: str, email: str, ip: str | None) -> None:
        """Clear only the pair counter. The window counters keep counting."""
        who = f"{scope.upper()}|{email.strip().lower()}"
        await self._store.reset(_key("pair", f"{who}|{ip or 'unknown'}", None))

    async def reserve_forgot(
        self, scope: str, email: str, ip: str | None, *, now: datetime | None = None
    ) -> Decision:
        at = now or datetime.now(UTC)
        who = f"{scope.upper()}|{email.strip().lower()}"
        rules = [
            self._window("fgta", who, self.FORGOT_ACCOUNT, at, None, counted=True),
            self._window("fgti", ip or "unknown", self.FORGOT_IP, at, None, counted=True),
        ]
        return await self._store.reserve(rules, at)


def enforce(decision: Decision) -> None:
    if not decision.allowed:
        raise Problem(
            429,
            "rate_limited",
            "Too many attempts. Try again later.",
            headers={"Retry-After": str(max(decision.retry_after_seconds, 1))},
        )
