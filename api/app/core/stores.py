"""PostgreSQL versions of the shared stores (the API runs as two tasks, so memory is not enough)."""

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import TenantContext
from app.core.db import tenant_session
from app.core.idempotency import KeyReused, StoredResponse
from app.core.jsontypes import JsonObject
from app.core.ratelimit import Attempts, Decision, Rule, plan

_ANON = TenantContext(user_id=None, tier=None)


class PgRateLimitStore:
    """Counters live behind SECURITY DEFINER functions: no application role can read or write the table.
    Each call is its own short transaction, so a failure is counted even when the request is rolled back."""

    async def get(self, key: str) -> Attempts | None:
        async with tenant_session(_ANON) as s:
            row = (await s.execute(text("SELECT * FROM fn_rl_get(:k)"), {"k": key})).one_or_none()
        return None if row is None else Attempts(row.failures, row.last_failure_at)

    async def record_failure(self, key: str, now: datetime, decay: timedelta) -> Attempts:
        async with tenant_session(_ANON) as s:
            row = (
                await s.execute(
                    text("SELECT * FROM fn_rl_record_failure(:k, :n, :d)"),
                    {"k": key, "n": now, "d": int(decay.total_seconds())},
                )
            ).one()
        return Attempts(row.failures, row.last_failure_at)

    async def reset(self, key: str) -> None:
        async with tenant_session(_ANON) as s:
            await s.execute(text("SELECT fn_rl_reset(:k)"), {"k": key})

    async def reserve(self, rules: Sequence[Rule], now: datetime) -> Decision:
        """One transaction: advisory locks on the keys (sorted, so no deadlock), read, decide, count. The
        lock serialises concurrent attempts on a key, so each sees the others' reservations. Uses only the
        existing definer functions."""
        async with tenant_session(_ANON) as s:
            for key in sorted({r.key for r in rules}):
                await s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": key})
            rows: dict[str, Attempts | None] = {}
            for r in rules:
                row = (await s.execute(text("SELECT * FROM fn_rl_get(:k)"), {"k": r.key})).one_or_none()
                rows[r.key] = None if row is None else Attempts(row.failures, row.last_failure_at)
            decision = plan(rows, rules, now)
            if decision.allowed:
                for r in (r for r in rules if r.counted_on_reserve):
                    await s.execute(
                        text("SELECT * FROM fn_rl_record_failure(:k, :n, :d)"),
                        {"k": r.key, "n": now, "d": int(r.decay.total_seconds())},
                    )
        return decision


class PgIdempotencyStore:
    """Runs inside the endpoint's transaction: the key, the change and the saved response commit together.
    A concurrent duplicate waits on the unique key until the first transaction ends."""

    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def claim(self, user_id: UUID, key: str, fingerprint: bytes) -> StoredResponse | None:
        inserted = (
            await self._s.execute(
                text(
                    "INSERT INTO idempotency_keys (user_id, key, fingerprint) VALUES (:u, :k, :f)"
                    " ON CONFLICT (user_id, key) DO NOTHING RETURNING id"
                ),
                {"u": user_id, "k": key, "f": fingerprint},
            )
        ).first()
        if inserted is not None:
            return None
        row = (
            await self._s.execute(
                text(
                    "SELECT fingerprint, status_code, response FROM idempotency_keys"
                    " WHERE user_id = :u AND key = :k"
                ),
                {"u": user_id, "k": key},
            )
        ).one()
        if bytes(row.fingerprint) != fingerprint:
            raise KeyReused
        if row.status_code is None:  # the first request failed after claiming: let this one run again
            return None
        body: JsonObject = row.response if isinstance(row.response, dict) else {}
        return StoredResponse(row.status_code, body)

    async def save(self, user_id: UUID, key: str, response: StoredResponse) -> None:
        await self._s.execute(
            text(
                "UPDATE idempotency_keys SET status_code = :c, response = CAST(:r AS jsonb)"
                " WHERE user_id = :u AND key = :k"
            ),
            {"c": response.status_code, "r": json.dumps(response.body), "u": user_id, "k": key},
        )


async def purge_ephemeral() -> None:
    async with tenant_session(_ANON, worker=True) as s:
        await s.execute(text("SELECT fn_purge_ephemeral()"))
