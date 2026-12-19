"""Tenant isolation for the tenancy roots, support grants, audit log and keys."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

import asyncpg
import pytest

from tests.conftest import alembic, dsn


@dataclass
class World:
    g: list[UUID]
    c: list[list[UUID]]


@pytest.fixture
async def world(su: asyncpg.Connection) -> World:
    g, c = [uuid4(), uuid4()], [[uuid4(), uuid4()], [uuid4(), uuid4()]]
    for i, gid in enumerate(g):
        await su.execute("INSERT INTO groups(id,name,alias) VALUES($1,'G',$2)", gid, gid.hex[:10].upper())
        for cid in c[i]:
            await su.execute(
                "INSERT INTO companies(id,group_id,name,alias) VALUES($1,$2,'C',$3)",
                cid,
                gid,
                cid.hex[:10].upper(),
            )
    return World(g, c)


@asynccontextmanager
async def as_tier(
    tier: str,
    group: UUID | None = None,
    company: UUID | None = None,
    plants: str = "*",
    user: UUID | None = None,
    *,
    admin: bool = True,
    role: str = "app_user",
) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(dsn(role))
    tx = conn.transaction()
    await tx.start()
    for k, v in (
        ("tier", tier),
        ("group_id", str(group or "")),
        ("company_id", str(company or "")),
        ("user_id", str(user or uuid4())),
        ("plant_ids", plants),
        ("is_admin", "on" if admin else ""),
    ):
        await conn.execute("SELECT set_config($1,$2,true)", f"app.{k}", v)
    try:
        yield conn
    finally:
        await tx.rollback()
        await conn.close()


async def grant(su: asyncpg.Connection, w: World, mode: str, scope: str = "company") -> UUID:
    gid: UUID = await su.fetchval(
        "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,granted_by)"
        " VALUES($1,$2,$3,$4,now()+interval '1 day','help',$5) RETURNING id",
        scope,
        w.g[0],
        w.c[0][0] if scope == "company" else None,
        mode,
        uuid4(),
    )
    return gid


READ, WRITE = "SELECT fn_can_read_company($1)", "SELECT fn_can_write_company($1)"


async def test_roles_cannot_bypass_rls(su: asyncpg.Connection) -> None:
    rows = await su.fetch("SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname LIKE 'app\\_%'")
    assert len(rows) == 4 and not any(r["rolsuper"] or r["rolbypassrls"] for r in rows)


async def test_every_table_forces_rls(su: asyncpg.Connection) -> None:
    bad = await su.fetch(
        "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=relnamespace WHERE nspname='public'"
        " AND relkind IN ('r','p') AND relname<>'alembic_version'"
        " AND NOT (relrowsecurity AND relforcerowsecurity)"
    )
    assert bad == []


async def test_app_roles_have_no_delete(su: asyncpg.Connection) -> None:
    bad = await su.fetch(
        "SELECT grantee, table_name FROM information_schema.role_table_grants WHERE"
        " grantee IN ('app_user','app_worker') AND privilege_type IN ('DELETE','TRUNCATE')"
    )
    assert bad == []


async def test_no_context_sees_nothing(world: World) -> None:
    conn = await asyncpg.connect(dsn("app_user"))
    for t in ("groups", "companies", "support_grants", "audit_log", "data_keys"):
        assert await conn.fetchval(f"SELECT count(*) FROM {t}") == 0
    await conn.close()


async def test_company_and_group_scope(world: World) -> None:
    w = world
    async with as_tier("company", w.g[0], w.c[0][0]) as db:
        assert [r["id"] for r in await db.fetch("SELECT id FROM companies")] == [w.c[0][0]]
        assert await db.fetchval(READ, w.c[0][0]) and not await db.fetchval(READ, w.c[0][1])
        done = await db.execute("UPDATE companies SET name='x' WHERE id=$1", w.c[0][1])
        assert done == "UPDATE 0"
    async with as_tier("group", w.g[0]) as db:
        assert {r["id"] for r in await db.fetch("SELECT id FROM companies")} == set(w.c[0])
        assert not await db.fetchval(READ, w.c[1][0])


async def test_group_cannot_insert_into_other_group(world: World) -> None:
    async with as_tier("group", world.g[0]) as db:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute("INSERT INTO companies(group_id,name,alias) VALUES($1,'X','XOTHER')", world.g[1])


async def test_platform_needs_a_grant(su: asyncpg.Connection, world: World) -> None:
    c = world.c[0][0]
    async with as_tier("platform") as db:
        assert not await db.fetchval(READ, c)
    await grant(su, world, "read_only")
    async with as_tier("platform") as db:
        assert await db.fetchval(READ, c) and not await db.fetchval(WRITE, c)
        assert not await db.fetchval(READ, world.c[0][1])
    await grant(su, world, "read_write", "group")
    async with as_tier("platform") as db:
        assert await db.fetchval(WRITE, c) and await db.fetchval(WRITE, world.c[0][1])
        assert not await db.fetchval(READ, world.c[1][0])


@pytest.mark.parametrize("end", ["revoked", "expired"])
async def test_access_ends_inside_an_open_transaction(su: asyncpg.Connection, world: World, end: str) -> None:
    c = world.c[0][0]
    if end == "revoked":
        gid = await grant(su, world, "read_write")
    else:
        await su.execute(
            "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,granted_by)"
            " VALUES('company',$1,$2,'read_write',clock_timestamp()+interval '700 ms','help',$3)",
            world.g[0],
            c,
            uuid4(),
        )
    async with as_tier("platform") as db:
        assert await db.fetchval(READ, c)
        if end == "revoked":
            await su.execute("UPDATE support_grants SET revoked_at=now() WHERE id=$1", gid)
        else:
            await asyncio.sleep(0.8)
        assert not await db.fetchval(READ, c) and not await db.fetchval(WRITE, c)
        assert c not in await db.fetchval("SELECT fn_readable_companies()")


GRANT = (
    "INSERT INTO support_grants"
    "(scope,group_id,company_id,mode,starts_at,ends_at,reason,granted_by,revoked_at)"
    " VALUES('company',$1,$2,'read_only',now()+$3::interval,now()+$4::interval,'x',$5,now()) RETURNING *"
)


async def test_grant_start_cannot_be_future(world: World) -> None:
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        day = timedelta(days=1)
        row = await db.fetchrow(GRANT, world.g[0], world.c[0][0], 10 * day, 20 * day, uuid4())
        now, me = await db.fetchrow("SELECT now(), app_user_id()")
        assert (row["starts_at"], row["granted_by"], row["revoked_at"]) == (now, me, None)
        with pytest.raises(asyncpg.CheckViolationError):
            await db.execute(GRANT, world.g[0], world.c[0][0], 10 * day, 31 * day, uuid4())


@pytest.mark.parametrize(
    "change",
    [
        "mode='read_write'",
        "ends_at=ends_at+interval '1 day'",
        "granted_by=gen_random_uuid()",
        "reason='other'",
        "deleted_at=now()",
        "revoked_at=now(), mode='read_write'",
    ],
)
async def test_grant_is_immutable(su: asyncpg.Connection, world: World, change: str) -> None:
    gid = await grant(su, world, "read_only")
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        with pytest.raises(asyncpg.RaiseError):
            await db.execute(f"UPDATE support_grants SET {change} WHERE id=$1", gid)


async def test_grant_is_revoked_once(su: asyncpg.Connection, world: World) -> None:
    gid = await grant(su, world, "read_only")
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        row = await db.fetchrow(
            "UPDATE support_grants SET revoked_at=now()+interval '9 day', revoked_by=gen_random_uuid()"
            " WHERE id=$1 RETURNING revoked_by=app_user_id() AS me, revoked_at<=clock_timestamp() AS past",
            gid,
        )
        assert row["me"] and row["past"]
        with pytest.raises(asyncpg.RaiseError):
            await db.execute("UPDATE support_grants SET revoked_at=NULL WHERE id=$1", gid)


async def test_only_the_group_pauses_a_company(su: asyncpg.Connection, world: World) -> None:
    g, c = world.g[0], world.c[0][0]
    async with as_tier("group", g) as db:
        for sql in ("paused=true, pause_reason='fees'", "paused=false"):
            assert await db.execute(f"UPDATE companies SET {sql} WHERE id=$1", c) == "UPDATE 1"
    for sql in ("paused=true, pause_reason='x'", "is_demo=true", "deleted_at=now()", "paused_by=id"):
        async with as_tier("company", g, c) as db:
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await db.execute(f"UPDATE companies SET {sql} WHERE id=$1", c)
    await su.execute("UPDATE companies SET paused=true, pause_reason='fees' WHERE id=$1", c)
    async with as_tier("company", g, c) as db:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute("UPDATE companies SET paused=false WHERE id=$1", c)


async def test_company_cannot_change_group(su: asyncpg.Connection, world: World) -> None:
    with pytest.raises(asyncpg.RaiseError):
        await su.execute("UPDATE companies SET group_id=$2 WHERE id=$1", world.c[0][0], world.g[1])


async def test_platform_cannot_grant_itself_access(world: World) -> None:
    async with as_tier("platform") as db:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute(
                "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,"
                "granted_by) VALUES('company',$1,$2,'read_write',now()+interval '1 day','x',$3)",
                world.g[0],
                world.c[0][0],
                uuid4(),
            )


async def test_grant_longer_than_30_days_is_refused(su: asyncpg.Connection, world: World) -> None:
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute(
            "INSERT INTO support_grants(scope,group_id,mode,ends_at,reason,granted_by)"
            " VALUES('group',$1,'read_only',now()+interval '31 day','x',$2)",
            world.g[0],
            uuid4(),
        )


async def test_plant_restriction() -> None:
    a, b = uuid4(), uuid4()
    for plants, want in (
        ("*", (True, True)),
        (f"{{{a}}}", (True, False)),
        ("{}", (False, False)),
        ("", (False, False)),
    ):
        async with as_tier("company", uuid4(), uuid4(), plants) as db:
            got = tuple([await db.fetchval("SELECT fn_plant_allowed($1)", p) for p in (a, b)])
            assert got == want


async def test_audit_is_append_only_even_for_superuser(su: asyncpg.Connection) -> None:
    await su.execute("INSERT INTO audit_log(action,entity_type) VALUES('create','x')")
    for sql in ("UPDATE audit_log SET action='y'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        with pytest.raises(asyncpg.RaiseError):
            await su.execute(sql)


async def test_audit_actor_cannot_be_forged(world: World) -> None:
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await db.execute(
                "INSERT INTO audit_log(actor_id,actor_tier,group_id,company_id,action,entity_type)"
                " VALUES($1,'company',$2,$3,'a','b')",
                uuid4(),
                world.g[0],
                world.c[0][0],
            )


AUDIT = (
    "INSERT INTO audit_log(actor_id,actor_tier,group_id,company_id,action,entity_type,support_session,at)"
    " VALUES(app_user_id(),app_tier(),$1,$2,$3,'claims',$4,'2020-01-01')"
)


async def test_audit_rows_cannot_be_planted(su: asyncpg.Connection, world: World) -> None:
    g, c, other = world.g[0], world.c[0][0], world.c[1][0]
    refused: list[tuple[str, UUID | None, UUID | None, UUID, UUID | None, str]] = [
        ("", None, None, g, c, "update"),
        ("platform", None, None, g, c, "update"),
        ("group", g, None, g, other, "update"),
        ("company", g, c, g, world.c[0][1], "update"),
        ("company", g, c, g, None, "update"),
        ("", None, None, g, other, "auth.signin_failed"),
    ]
    for tier, cg, cc, group, company, action in refused:
        async with as_tier(tier, cg, cc) as db:
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await db.execute(AUDIT, group, company, action, False)
    for action in ("auth.signin_failed", "link.opened"):
        async with as_tier("") as db:
            await db.execute(AUDIT, g, c, action, True)


async def test_support_session_is_set_by_the_database_and_seen_by_customers(
    su: asyncpg.Connection, world: World
) -> None:
    g, c = world.g[0], world.c[0][0]
    await grant(su, world, "read_only")
    conn = await asyncpg.connect(dsn("app_user"))
    async with conn.transaction():
        await conn.execute(
            "SELECT set_config('app.tier','platform',true), set_config('app.user_id',$1,true)", str(uuid4())
        )
        await conn.execute(AUDIT, g, c, "support.read", False)
        await conn.execute(AUDIT, g, None, "platform.internal", True)
    await conn.close()
    seen = "SELECT action, support_session, at > now()-interval '1 hour' AS fresh FROM audit_log"
    for tier, company in (("company", c), ("group", None)):
        async with as_tier(tier, g, company) as db:
            assert [tuple(r) for r in await db.fetch(seen)] == [("support.read", True, True)]
    async with as_tier("company", g, world.c[0][1]) as db:
        assert await db.fetch(seen) == []
    async with as_tier("company", g, c) as db:
        await db.execute(AUDIT, g, c, "update", True)
        assert not await db.fetchval("SELECT support_session FROM audit_log WHERE action='update'")


async def test_alias_is_immutable(su: asyncpg.Connection, world: World) -> None:
    with pytest.raises(asyncpg.RaiseError):
        await su.execute("UPDATE companies SET alias='NEWALIAS' WHERE id=$1", world.c[0][0])


async def test_migrations_go_down_and_up(su: asyncpg.Connection) -> None:
    alembic("downgrade", "base")
    left = await su.fetch(
        "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=relnamespace"
        " WHERE nspname='public' AND relkind='r' AND relname<>'alembic_version'"
        " UNION ALL SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid=pronamespace"
        " WHERE nspname='public'"
    )
    alembic("upgrade", "head")
    assert left == []
