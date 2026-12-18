import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.context import TenantContext
from app.core.db import tenant_session
from app.core.idempotency import KeyReused, StoredResponse
from app.core.ratelimit import RateLimiter
from app.core.stores import PgIdempotencyStore, PgRateLimitStore, purge_ephemeral

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
DAY = timedelta(hours=1)


async def test_counter_is_shared_by_separate_connections() -> None:
    """Two API tasks hold no common memory: all state is in the database."""
    a, b = PgRateLimitStore(), PgRateLimitStore()
    key = f"k-{uuid4()}"
    await asyncio.gather(*(s.record_failure(key, NOW, DAY) for s in (a, b) * 5))
    row = await a.get(key)
    assert row is not None and row.failures == 10 and row.last_failure_at == NOW
    limiter = RateLimiter(b)
    assert not (await limiter.check(key, now=NOW)).allowed
    await a.reset(key)
    assert (await limiter.check(key, now=NOW)).allowed


async def test_counter_decays_after_the_window() -> None:
    s, key = PgRateLimitStore(), f"k-{uuid4()}"
    for _ in range(4):
        await s.record_failure(key, NOW, DAY)
    again = await s.record_failure(key, NOW + timedelta(hours=2), DAY)
    assert again.failures == 1
    assert await s.get(f"missing-{uuid4()}") is None


async def test_application_roles_cannot_touch_the_counter_table() -> None:
    ctx = TenantContext(uuid4(), "company", uuid4(), uuid4())
    for sql in ("SELECT * FROM rate_limit_counters", "UPDATE rate_limit_counters SET failures = 0"):
        with pytest.raises(DBAPIError):
            async with tenant_session(ctx) as s:
                await s.execute(text(sql))


@pytest.fixture
async def user(su: asyncpg.Connection) -> TenantContext:
    uid = uuid4()
    await su.execute(
        "INSERT INTO users(id,tier,is_admin,name_enc,email_enc,email_hmac,status)"
        " VALUES($1,'platform',true,'n','e',$2,'active')",
        uid,
        uid.bytes,
    )
    return TenantContext(uid, "platform")


async def test_idempotency_claim_replay_and_conflict(user: TenantContext) -> None:
    assert user.user_id is not None
    uid, key = user.user_id, f"key-{uuid4().hex[:12]}"
    async with tenant_session(user) as s:
        store = PgIdempotencyStore(s)
        assert await store.claim(uid, key, b"f1") is None
        await store.save(uid, key, StoredResponse(201, {"id": "x"}))
    async with tenant_session(user) as s:
        store = PgIdempotencyStore(s)
        assert await store.claim(uid, key, b"f1") == StoredResponse(201, {"id": "x"})
        with pytest.raises(KeyReused):
            await store.claim(uid, key, b"other")


async def test_idempotency_key_of_a_failed_request_is_free_again(user: TenantContext) -> None:
    assert user.user_id is not None
    key = f"key-{uuid4().hex[:12]}"
    with pytest.raises(RuntimeError):
        async with tenant_session(user) as s:
            assert await PgIdempotencyStore(s).claim(user.user_id, key, b"f") is None
            raise RuntimeError("business failure")
    async with tenant_session(user) as s:
        assert await PgIdempotencyStore(s).claim(user.user_id, key, b"f") is None


async def test_keys_are_per_user_and_invisible_to_others(su: asyncpg.Connection, user: TenantContext) -> None:
    assert user.user_id is not None
    key = f"key-{uuid4().hex[:12]}"
    async with tenant_session(user) as s:
        await PgIdempotencyStore(s).claim(user.user_id, key, b"f")
    other = uuid4()
    await su.execute(
        "INSERT INTO users(id,tier,is_admin,name_enc,email_enc,email_hmac,status)"
        " VALUES($1,'platform',true,'n','e',$2,'active')",
        other,
        other.bytes,
    )
    async with tenant_session(TenantContext(other, "platform")) as s:
        seen = (
            await s.execute(text("SELECT count(*) FROM idempotency_keys WHERE key = :k"), {"k": key})
        ).scalar_one()
        assert seen == 0
        assert await PgIdempotencyStore(s).claim(other, key, b"different") is None


async def test_purge_removes_only_old_rows(su: asyncpg.Connection, user: TenantContext) -> None:
    assert user.user_id is not None
    await su.execute(
        "INSERT INTO rate_limit_counters VALUES('old-k', 3, now() - interval '2 days'), ('new-k', 1, now())"
    )
    await su.execute(
        "INSERT INTO idempotency_keys(user_id,key,fingerprint,created_at)"
        " VALUES($1,'old-key-1234','f',now()-interval '2 days')",
        user.user_id,
    )
    await purge_ephemeral()
    assert await su.fetchval("SELECT count(*) FROM rate_limit_counters WHERE key IN ('old-k')") == 0
    assert await su.fetchval("SELECT count(*) FROM rate_limit_counters WHERE key = 'new-k'") == 1
    assert await su.fetchval("SELECT count(*) FROM idempotency_keys WHERE key = 'old-key-1234'") == 0


async def test_fn_auth_user_returns_context_columns_only(user: TenantContext) -> None:
    async with tenant_session(TenantContext(None, None)) as s:
        row = (await s.execute(text("SELECT * FROM fn_auth_user(:u)"), {"u": user.user_id})).one()
        assert row.tier == "platform" and row.status == "active" and row.is_admin
        none = (await s.execute(text("SELECT * FROM fn_auth_user(:u)"), {"u": uuid4()})).first()
        assert none is None
