"""Tenant isolation for the tenancy roots, support grants, audit log and keys."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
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
    tier: str, group: UUID | None = None, company: UUID | None = None, plants: str = "*"
) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(dsn("app_user"))
    tx = conn.transaction()
    await tx.start()
    for k, v in (
        ("tier", tier),
        ("group_id", str(group or "")),
        ("company_id", str(company or "")),
        ("user_id", str(uuid4())),
        ("plant_ids", plants),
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


@pytest.mark.parametrize(
    "end", ["revoked_at=now()", "starts_at=now()-interval '2 day', ends_at=clock_timestamp()"]
)
async def test_access_ends_inside_an_open_transaction(su: asyncpg.Connection, world: World, end: str) -> None:
    gid, c = await grant(su, world, "read_write"), world.c[0][0]
    async with as_tier("platform") as db:
        assert await db.fetchval(READ, c)
        await su.execute(f"UPDATE support_grants SET {end} WHERE id=$1", gid)
        assert not await db.fetchval(READ, c) and not await db.fetchval(WRITE, c)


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
