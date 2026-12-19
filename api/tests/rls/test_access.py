"""Sign-in functions, last-admin protection, personal tables and other rules of migration 0002."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import asyncpg
import pytest

from tests.conftest import dsn
from tests.rls.test_base_rls import World, as_tier, world

__all__ = ["world"]


async def add_user(
    su: asyncpg.Connection,
    tier: str,
    group: UUID | None = None,
    company: UUID | None = None,
    *,
    admin: bool = True,
    status: str = "active",
    mail: bytes | None = None,
) -> UUID:
    uid: UUID = await su.fetchval(
        "INSERT INTO users"
        "(tier,group_id,company_id,is_admin,status,name_enc,email_enc,email_hmac,password_hash)"
        " VALUES($1,$2,$3,$4,$5,'n','e',$6,'hash') RETURNING id",
        tier,
        group,
        company,
        admin,
        status,
        mail or uuid4().bytes,
    )
    return uid


async def subscribe(su: asyncpg.Connection, group: UUID, company: UUID, days: int = 30) -> None:
    boss = await add_user(su, "platform")
    today = datetime.now(UTC).date()
    await su.execute(
        "INSERT INTO subscriptions(group_id,company_id,status,starts_on,ends_on,approved_by)"
        " VALUES($1,$2,'active',$3,$4,$5)",
        group,
        company,
        today - timedelta(days=60),
        today + timedelta(days=days),
        boss,
    )


async def test_auth_lookup_needs_tier_alias_and_email(su: asyncpg.Connection, world: World) -> None:
    g, c, mail = world.g[0], world.c[0][0], uuid4().bytes
    ids = {
        "company": await add_user(su, "company", g, c, mail=mail),
        "group": await add_user(su, "group", g, mail=mail),
        "platform": await add_user(su, "platform", mail=mail),
    }
    alias = {
        "company": c.hex[:10].upper(),
        "group": g.hex[:10].upper(),
        "platform": "",
    }
    conn = await asyncpg.connect(dsn("app_user"))
    sql = "SELECT * FROM fn_auth_lookup($1,$2,$3)"
    for tier, uid in ids.items():
        row = await conn.fetchrow(sql, tier, alias[tier], mail)
        assert list(row.keys()) == ["user_id", "group_id", "company_id", "status", "password_hash"]
        assert row["user_id"] == uid
        assert await conn.fetch(sql, tier, alias[tier], b"other") == []
    assert await conn.fetch(sql, "company", world.c[0][1].hex[:10].upper(), mail) == []
    assert await conn.fetch(sql, "group", alias["company"], mail) == []
    assert await conn.fetchval("SELECT count(*) FROM users") == 0
    await conn.close()


async def test_definer_functions_are_closed_and_pinned(su: asyncpg.Connection) -> None:
    rows = await su.fetch(
        "SELECT p.proname, p.proconfig, r.rolname, has_function_privilege('public', p.oid, 'EXECUTE') AS open"
        " FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner"
        " WHERE p.prosecdef AND p.pronamespace='public'::regnamespace"
    )
    base = {"fn_group_of", "fn_has_grant", "fn_can_read_company", "fn_can_write_company"}
    assert len(rows) >= 12
    for r in rows:
        assert r["rolname"] == "app_definer", r["proname"]
        assert r["proconfig"] and "search_path" in r["proconfig"][0], r["proname"]
        assert not r["open"] or r["proname"] in base, r["proname"]


async def test_token_lookups(su: asyncpg.Connection, world: World) -> None:
    g, c = world.g[0], world.c[0][0]
    uid, token, invite = await add_user(su, "company", g, c), uuid4().bytes, uuid4().bytes
    later = datetime.now(UTC) + timedelta(hours=71)
    await su.execute(
        "INSERT INTO refresh_tokens(user_id,family_id,token_hash,expires_at,revoked_at)"
        " VALUES($1,$2,$3,$4,now())",
        uid,
        uuid4(),
        token,
        later,
    )
    await su.execute(
        "INSERT INTO invites(user_id,token_hash,expires_at) VALUES($1,$2,$3)", uid, invite, later
    )
    conn = await asyncpg.connect(dsn("app_user"))
    row = await conn.fetchrow("SELECT * FROM fn_auth_refresh_token($1)", token)
    assert (row["user_id"], row["tier"], row["group_id"], row["company_id"]) == (uid, "company", g, c)
    assert row["revoked_at"]
    row = await conn.fetchrow("SELECT * FROM fn_auth_invite($1)", invite)
    assert (row["user_id"], row["company_id"], row["purpose"], row["used_at"]) == (uid, c, "invite", None)
    assert await conn.fetch("SELECT * FROM fn_auth_invite($1)", token) == []
    await conn.close()
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute(
            "INSERT INTO invites(user_id,token_hash,expires_at) VALUES($1,$2,$3)",
            uid,
            uuid4().bytes,
            later + timedelta(hours=2),
        )


async def test_session_state(su: asyncpg.Connection, world: World) -> None:
    g, c = world.g[0], world.c[0][0]
    uid, boss = await add_user(su, "company", g, c), await add_user(su, "group", g)
    await add_user(su, "company", g, c)
    conn = await asyncpg.connect(dsn("app_user"))

    async def state(user: UUID) -> str:
        return str(await conn.fetchval("SELECT fn_auth_session_state($1)", user))

    assert await state(uuid4()) == "user_inactive"
    assert await state(uid) == "subscription_inactive"
    await subscribe(su, g, c, days=-1)
    assert await state(uid) == "subscription_inactive"
    await subscribe(su, g, c)
    assert (await state(uid), await state(boss)) == ("ok", "ok")
    await su.execute("UPDATE companies SET paused=true, pause_reason='x' WHERE id=$1", c)
    assert (await state(uid), await state(boss)) == ("company_paused", "ok")
    await su.execute("UPDATE groups SET status='inactive' WHERE id=$1", g)
    assert (await state(uid), await state(boss)) == ("group_inactive", "group_inactive")
    await su.execute("UPDATE users SET status='inactive' WHERE id=$1", uid)
    assert await state(uid) == "user_inactive"
    await conn.close()


async def test_failed_signins_are_counted_and_private(su: asyncpg.Connection, world: World) -> None:
    c, mail = world.c[0][0], uuid4().bytes
    ip = f"10.{c.bytes[0]}.{c.bytes[1]}.{c.bytes[2]}"
    conn = await asyncpg.connect(dsn("app_user"))
    for alias in (c.hex[:10].upper(), c.hex[:10].upper(), "NOSUCH"):
        await conn.execute(
            "SELECT fn_auth_record_failed_signin('company',$1,$2,$3::text::inet)", alias, mail, ip
        )
    row = await conn.fetchrow(
        "SELECT * FROM fn_auth_failed_signins('company',$1,$2,$3::text::inet,now()-interval '1 hour')",
        c.hex[:10].upper(),
        mail,
        ip,
    )
    assert (row["by_account"], row["by_ip"]) == (2, 3) and row["last_at"]
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await conn.execute("INSERT INTO failed_signins(tier,email_hmac) VALUES('company','x')")
    await conn.close()
    count = "SELECT count(*) FROM failed_signins WHERE email_hmac=$1"
    for tier, g, co, want in (
        ("company", world.g[0], c, 2),
        ("group", world.g[0], None, 2),
        ("company", world.g[0], world.c[0][1], 0),
        ("platform", None, None, 1),
    ):
        async with as_tier(tier, g, co) as db:
            assert await db.fetchval(count, mail) == want


@pytest.mark.parametrize("tier", ["platform", "group", "company"])
@pytest.mark.parametrize("change", ["status='inactive'", "deleted_at=now()"])
async def test_last_admin_stays(su: asyncpg.Connection, world: World, tier: str, change: str) -> None:
    if tier == "platform":
        await su.execute("SET session_replication_role=replica")
        await su.execute("UPDATE users SET status='inactive' WHERE tier='platform'")
        await su.execute("SET session_replication_role=origin")
    g = None if tier == "platform" else world.g[0]
    c = world.c[0][0] if tier == "company" else None
    a, b = await add_user(su, tier, g, c), await add_user(su, tier, g, c)
    await add_user(su, tier, g, c, status="invited")
    if g:  # Admins of other scopes do not count.
        await add_user(su, "company", g, world.c[0][1])
        await add_user(su, "group", world.g[1])
    async with as_tier(tier, g, c) as db:
        assert await db.execute(f"UPDATE users SET {change} WHERE id=$1", a) == "UPDATE 1"
        with pytest.raises(asyncpg.CheckViolationError, match="at least one active admin"):
            await db.execute(f"UPDATE users SET {change} WHERE id=$1", b)
    async with as_tier(tier, g, c) as db:
        with pytest.raises(asyncpg.CheckViolationError):
            await db.execute(f"UPDATE users SET {change} WHERE id = ANY($1)", [a, b])


async def test_last_admin_cannot_be_demoted(su: asyncpg.Connection, world: World) -> None:
    uid = await add_user(su, "company", world.g[0], world.c[0][0])
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        with pytest.raises(asyncpg.CheckViolationError):
            await db.execute("UPDATE users SET is_admin=false WHERE id=$1", uid)


async def only_admins(su: asyncpg.Connection, tier: str, keep: list[UUID]) -> None:
    """Tests share the platform tier, so switch off every other platform user first."""
    if tier != "platform":
        return
    await su.execute("SET session_replication_role=replica")
    await su.execute("UPDATE users SET status='inactive' WHERE tier='platform' AND id <> ALL($1)", keep)
    await su.execute("SET session_replication_role=origin")


OFF = "UPDATE users SET status='inactive' WHERE id=$1"
GONE = (
    "UPDATE users SET status='anonymised', email_enc=NULL, email_hmac=NULL, phone_enc=NULL,"
    " password_hash=NULL, totp_secret_enc=NULL, mfa_enabled=false WHERE id=$1"
)


@pytest.mark.parametrize("tier", ["platform", "group", "company"])
async def test_two_admins_cannot_remove_each_other(su: asyncpg.Connection, world: World, tier: str) -> None:
    g = None if tier == "platform" else world.g[0]
    c = world.c[0][0] if tier == "company" else None
    users = [await add_user(su, tier, g, c), await add_user(su, tier, g, c)]
    await only_admins(su, tier, users)
    async with as_tier(tier, g, c, user=users[0]) as one, as_tier(tier, g, c, user=users[1]) as two:
        await one.execute(OFF, users[1])
        second = asyncio.create_task(two.execute(OFF, users[0]))
        await asyncio.sleep(0.2)
        waited = not second.done()
        await one.execute("COMMIT")
        with pytest.raises(asyncpg.CheckViolationError):
            await second
        assert waited
    left = await su.fetchval("SELECT count(*) FROM users WHERE id = ANY($1) AND status='active'", users)
    assert left == 1


async def test_withdrawal_and_removal_at_once_take_turns(su: asyncpg.Connection, world: World) -> None:
    """Withdrawal may remove the last admin, but a removal running beside it must see the result."""
    g, c = world.g[0], world.c[0][0]
    users = [await add_user(su, "company", g, c), await add_user(su, "company", g, c)]
    async with as_tier("company", g, c, user=users[0]) as one, as_tier("company", g, c) as two:
        await one.execute(GONE, users[0])
        second = asyncio.create_task(two.execute(OFF, users[1]))
        await asyncio.sleep(0.2)
        await one.execute("COMMIT")
        with pytest.raises(asyncpg.CheckViolationError):
            await second


async def test_user_cannot_change_scope(su: asyncpg.Connection, world: World) -> None:
    uid = await add_user(su, "company", world.g[0], world.c[0][0])
    async with as_tier("group", world.g[0]) as db:
        with pytest.raises(asyncpg.RaiseError):
            await db.execute("UPDATE users SET company_id=$2 WHERE id=$1", uid, world.c[0][1])


async def test_company_tier_cannot_create_higher_tiers(world: World) -> None:
    for tier, group in (("platform", None), ("group", world.g[0])):
        async with as_tier("company", world.g[0], world.c[0][0]) as db:
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await db.execute(
                    "INSERT INTO users(tier,group_id,is_admin,name_enc,email_enc,email_hmac)"
                    " VALUES($1,$2,true,'n','e','h')",
                    tier,
                    group,
                )


async def test_email_is_unique_per_scope(su: asyncpg.Connection, world: World) -> None:
    mail = uuid4().bytes
    for c in world.c[0]:
        await add_user(su, "company", world.g[0], c, mail=mail)
    with pytest.raises(asyncpg.UniqueViolationError):
        await add_user(su, "company", world.g[0], world.c[0][0], mail=mail)


async def test_anonymised_user_keeps_no_personal_data(su: asyncpg.Connection, world: World) -> None:
    uid = await add_user(su, "company", world.g[0], world.c[0][0], admin=False)
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute("UPDATE users SET status='anonymised' WHERE id=$1", uid)
    await su.execute(
        "UPDATE users SET status='anonymised', email_enc=NULL, email_hmac=NULL, password_hash=NULL"
        " WHERE id=$1",
        uid,
    )


async def test_group_requests_but_cannot_activate(world: World) -> None:
    sql = (
        "INSERT INTO subscriptions(group_id,company_id,status,starts_on,ends_on,approved_by)"
        " VALUES($1,$2,$3,'2026-01-01','2027-01-01',$4)"
    )
    g, c = world.g[0], world.c[0][0]
    async with as_tier("group", g) as db:
        await db.execute(sql, g, c, "requested", None)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute(
                "UPDATE subscriptions SET status='active', approved_by=app_user_id() WHERE company_id=$1", c
            )
    async with as_tier("company", g, c) as db:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute(sql, g, c, "requested", None)


async def test_notify_colleague_without_reading(su: asyncpg.Connection, world: World) -> None:
    mate = await add_user(su, "company", world.g[0], world.c[0][0])
    stranger = await add_user(su, "company", world.g[0], world.c[0][1])
    sql = "INSERT INTO notifications(user_id,type,title) VALUES($1,'t','t')"
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        await db.execute(sql, mate)
        assert await db.fetchval("SELECT count(*) FROM notifications") == 0
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute(sql, stranger)


async def test_generic_mail_domains_are_refused(world: World) -> None:
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        sql = "INSERT INTO allowed_email_domains(group_id,company_id,domain) VALUES($1,$2,$3)"
        await db.execute(sql, world.g[0], world.c[0][0], "works.example.com")
        with pytest.raises(asyncpg.CheckViolationError):
            await db.execute(sql, world.g[0], world.c[0][0], "gmail.com")


async def test_actor_and_author_cannot_be_forged(su: asyncpg.Connection, world: World) -> None:
    g, c = world.g[0], world.c[0][0]
    other = await add_user(su, "group", g)
    async with as_tier("group", g) as db:
        row = await db.fetchrow(
            "INSERT INTO roles(group_id,company_id,name,created_by) VALUES($1,$2,'R',$3)"
            " RETURNING created_by = app_user_id() AS me",
            g,
            c,
            other,
        )
        assert row["me"]
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute(
                "INSERT INTO subscriptions(group_id,company_id,requested_by) VALUES($1,$2,$3)", g, c, other
            )
