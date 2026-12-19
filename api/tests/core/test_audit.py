import json
from dataclasses import dataclass
from typing import cast
from uuid import UUID, uuid4

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.audit import MASK, mask, write_audit
from app.core.context import TenantContext
from app.core.db import tenant_session
from app.core.jsontypes import JsonValue


def test_mask_personal_fields_nested_and_by_pattern() -> None:
    before = {
        "name_enc": "x", "email_enc": "x", "email_hmac": "x", "phone": "9", "password_hash": "h",
        "totp_secret_enc": "s", "refresh_token": "t", "recovery_code": "r", "status": "active",
        "contacts": [{"email": "a@b.in", "role": "owner"}], "note": "mail jane@corp.in today",
        "sum_insured": 100, "flag": True, "none": None,
    }  # fmt: skip
    out = mask(cast(JsonValue, before))
    assert isinstance(out, dict)
    for k in ("name_enc", "email_enc", "email_hmac", "phone", "password_hash", "totp_secret_enc",
              "refresh_token", "recovery_code", "note"):  # fmt: skip
        assert out[k] == MASK, k
    assert out["contacts"] == [{"email": MASK, "role": "owner"}]
    assert (out["status"], out["sum_insured"], out["flag"], out["none"]) == ("active", 100, True, None)
    assert before["phone"] == "9"  # input untouched


def test_name_is_masked_for_users_only() -> None:
    assert mask({"name": "Asha Verma"}, "users") == {"name": MASK}
    assert mask({"name": "Acme Foods"}, "companies") == {"name": "Acme Foods"}


@dataclass
class Org:
    group: UUID
    company: UUID


@pytest.fixture
async def org(su: asyncpg.Connection) -> Org:
    g, c = uuid4(), uuid4()
    await su.execute("INSERT INTO groups(id,name,alias) VALUES($1,'G',$2)", g, g.hex[:10].upper())
    await su.execute(
        "INSERT INTO companies(id,group_id,name,alias) VALUES($1,$2,'C',$3)", c, g, c.hex[:10].upper()
    )
    return Org(g, c)


async def test_company_user_writes_row_with_actor_from_context(su: asyncpg.Connection, org: Org) -> None:
    u, e = uuid4(), uuid4()
    ctx = TenantContext(u, "company", org.group, org.company, ip="203.0.113.7")
    async with tenant_session(ctx) as s:
        await write_audit(
            s, ctx, action="policy.update", entity_type="policies", entity_id=e,
            before={"status": "draft", "email": "a@b.in"}, after={"status": "active"},
        )  # fmt: skip
    row = await su.fetchrow("SELECT * FROM audit_log WHERE entity_id = $1", e)
    assert row is not None
    assert (row["actor_id"], row["actor_tier"]) == (u, "company")
    assert (row["group_id"], row["company_id"]) == (org.group, org.company)
    assert str(row["ip"]) == "203.0.113.7" and row["request_id"] == ctx.request_id
    assert row["support_session"] is False
    assert json.loads(row["before"]) == {"status": "draft", "email": MASK}
    assert json.loads(row["after"]) == {"status": "active"}


async def test_insert_works_when_the_writer_cannot_read_the_row_back(su: asyncpg.Connection) -> None:
    """A signed-out sign-in event is unreadable to its writer (the SELECT policy denies tier NULL).
    With RETURNING the insert would fail; write_audit must not use it."""
    e = uuid4()
    ctx = TenantContext(None, None, ip="not-an-ip")
    async with tenant_session(ctx) as s:
        await write_audit(s, ctx, action="auth.signin_failed", entity_type="users", entity_id=e)
        seen = (
            await s.execute(text("SELECT count(*) FROM audit_log WHERE entity_id = :e"), {"e": e})
        ).scalar_one()
        assert seen == 0
    row = await su.fetchrow("SELECT actor_id, actor_tier, ip FROM audit_log WHERE entity_id = $1", e)
    assert row is not None and row["actor_id"] is None and row["actor_tier"] is None and row["ip"] is None


async def test_support_session_is_marked_when_platform_acts_in_a_company(
    su: asyncpg.Connection, org: Org
) -> None:
    await su.execute(
        "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,granted_by)"
        " VALUES('company',$1,$2,'read_only',now()+interval '1 day','help',$3)",
        org.group, org.company, uuid4(),
    )  # fmt: skip
    e = uuid4()
    ctx = TenantContext(uuid4(), "platform")
    async with tenant_session(ctx) as s:
        await write_audit(
            s, ctx, action="support.view", entity_type="policies", entity_id=e,
            group_id=org.group, company_id=org.company,
        )  # fmt: skip
    row = await su.fetchrow("SELECT support_session, actor_tier FROM audit_log WHERE entity_id = $1", e)
    assert row is not None and row["support_session"] is True and row["actor_tier"] == "platform"


async def test_platform_without_grant_cannot_write_into_a_company(org: Org) -> None:
    ctx = TenantContext(uuid4(), "platform")
    with pytest.raises(DBAPIError):
        async with tenant_session(ctx) as s:
            await write_audit(
                s, ctx, action="support.view", entity_type="x", group_id=org.group, company_id=org.company
            )


async def test_rolls_back_with_the_callers_transaction(su: asyncpg.Connection, org: Org) -> None:
    e = uuid4()
    ctx = TenantContext(uuid4(), "company", org.group, org.company)
    with pytest.raises(RuntimeError):
        async with tenant_session(ctx) as s:
            await write_audit(s, ctx, action="x.create", entity_type="x", entity_id=e)
            raise RuntimeError("business failure")
    assert await su.fetchval("SELECT count(*) FROM audit_log WHERE entity_id = $1", e) == 0


async def test_cannot_write_into_another_company(org: Org, su: asyncpg.Connection) -> None:
    other = uuid4()
    await su.execute(
        "INSERT INTO companies(id,group_id,name,alias) VALUES($1,$2,'C',$3)",
        other,
        org.group,
        other.hex[:10].upper(),
    )
    ctx = TenantContext(uuid4(), "company", org.group, org.company)
    with pytest.raises(DBAPIError):
        async with tenant_session(ctx) as s:
            await write_audit(s, ctx, action="x.create", entity_type="x", company_id=other)


async def test_audit_log_is_append_only_for_the_app(org: Org) -> None:
    e = uuid4()
    ctx = TenantContext(uuid4(), "company", org.group, org.company)
    async with tenant_session(ctx) as s:
        await write_audit(s, ctx, action="x.create", entity_type="x", entity_id=e)
    with pytest.raises(DBAPIError):
        async with tenant_session(ctx) as s:
            await s.execute(text("UPDATE audit_log SET action = 'y' WHERE entity_id = :e"), {"e": e})
