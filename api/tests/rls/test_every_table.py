"""Spec section 4.4 for every table, driven by tests/rls/catalogue.py and the database catalogue."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import asyncpg
import pytest

from tests.conftest import dsn
from tests.rls.catalogue import (
    COMPANY_TABLES,
    DEDICATED,
    LIBRARY,
    PERSONAL,
    RULES,
    SOON,
    USUAL,
    VIA_POLICY,
    Catalogue,
    Cell,
    Row,
    build,
    insert,
)
from tests.rls.test_base_rls import as_tier

DENIED = asyncpg.InsufficientPrivilegeError
UPDATABLE = [t for t in COMPANY_TABLES if RULES.get(t, USUAL).update]
GRANTED = [t for t in COMPANY_TABLES if RULES.get(t, USUAL).platform_needs_grant]
# Written by the group, and carrying company_id (an invite follows its user instead).
GROUP_WRITES = [t for t in COMPANY_TABLES if t not in RULES and t != "invites"]
every_company_table = pytest.mark.parametrize("table", COMPANY_TABLES)


@pytest.fixture(scope="module")
async def cat() -> AsyncIterator[Catalogue]:
    su = await asyncpg.connect(dsn("postgres"))
    yield await build(su)
    await su.close()


@asynccontextmanager
async def company(cat: Catalogue, cell: Cell, plants: str = "*") -> AsyncIterator[asyncpg.Connection]:
    async with as_tier("company", cell.group, cell.company, plants, cell.id("users")) as db:
        yield db


@asynccontextmanager
async def group(cat: Catalogue, n: int) -> AsyncIterator[asyncpg.Connection]:
    async with as_tier("group", cat.cells[n][0][0].group, user=cat.group_admins[n]) as db:
        yield db


@asynccontextmanager
async def platform(cat: Catalogue) -> AsyncIterator[asyncpg.Connection]:
    async with as_tier("platform", user=cat.lib["platform_user"]) as db:
        yield db


@asynccontextmanager
async def support(
    su: asyncpg.Connection, cell: Cell, mode: str, *, whole_group: bool = False, lasts: str = "1 day"
) -> AsyncIterator[UUID]:
    gid: UUID = await su.fetchval(
        "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,granted_by)"
        " VALUES($1,$2,$3,$4,clock_timestamp()+$5::text::interval,'help',$6) RETURNING id",
        "group" if whole_group else "company",
        cell.group,
        None if whole_group else cell.company,
        mode,
        lasts,
        uuid4(),
    )
    try:
        yield gid
    finally:
        await su.execute("DELETE FROM support_grants WHERE id=$1", gid)


def all_cells(cat: Catalogue) -> list[Cell]:
    return [cell for g in cat.cells for c in g for cell in c]


async def visible(db: asyncpg.Connection, table: str, cells: list[Cell]) -> set[UUID]:
    sql = f"SELECT id FROM {table} WHERE id = ANY($1)"
    return {r["id"] for r in await db.fetch(sql, [c.id(table) for c in cells])}


async def may_insert(db: asyncpg.Connection, cat: Catalogue, table: str, cell: Cell) -> bool:
    """True when access control let the row through. A duplicate also means that it did."""
    row = cat.row(table, cell)
    if "given_by" in row:
        row["given_by"] = await db.fetchval("SELECT app_user_id()")
    try:
        async with db.transaction():
            await insert(db, table, row)
    except DENIED:
        return False
    except asyncpg.UniqueViolationError:
        return True
    return True


async def may_update(db: asyncpg.Connection, table: str, cell: Cell) -> bool:
    try:
        async with db.transaction():
            done = await db.execute(f"UPDATE {table} SET id=id WHERE id=$1", cell.id(table))
    except DENIED:
        return False
    return bool(done == "UPDATE 1")


# --- coverage and structure -------------------------------------------------------------------------


async def test_every_table_is_covered(su: asyncpg.Connection) -> None:
    tables = {
        r["relname"]
        for r in await su.fetch(
            "SELECT relname FROM pg_class WHERE relnamespace='public'::regnamespace"
            " AND relkind IN ('r','p') AND relname<>'alembic_version'"
        )
    }
    covered = [*COMPANY_TABLES, *LIBRARY, *PERSONAL, *DEDICATED]
    assert len(covered) == len(set(covered))
    assert set(covered) == tables, "add the new table to tests/rls/catalogue.py"


async def test_no_single_column_tenant_fk(su: asyncpg.Connection) -> None:
    """A key between company tables carries company_id. Only "who acted" columns may skip it."""
    rows = await su.fetch("""
      SELECT conrelid::regclass::text t, confrelid::regclass::text p,
        ARRAY(SELECT attname::text FROM pg_attribute a WHERE a.attrelid=conrelid AND a.attnum=ANY(conkey))
          cols
      FROM pg_constraint k WHERE contype='f'
        AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid=conrelid AND attname='company_id')
        AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid=confrelid AND attname='company_id')""")
    triggers = await su.fetch(
        "SELECT tgrelid::regclass::text t, pg_get_triggerdef(oid) d FROM pg_trigger"
        " WHERE tgfoid='fn_actor'::regproc"
    )
    acted = {r["t"]: r["d"] for r in triggers}
    bad = [
        (r["t"], r["cols"])
        for r in rows
        if not {"company_id", "claim_id", "incident_id"} & set(r["cols"])
        and not (r["p"] == "users" and len(r["cols"]) == 1 and f"'{r['cols'][0]}'" in acted.get(r["t"], ""))
    ]
    assert len(rows) > 50 and bad == []
    # Keys inside one claim rely on claim_id, which is itself keyed with company_id.
    single = [(r["t"], r["cols"]) for r in rows if len(r["cols"]) == 1 and r["p"] != "users"]
    assert single == []


async def test_every_foreign_key_is_indexed(su: asyncpg.Connection) -> None:
    rows = await su.fetch("""
      SELECT conrelid::regclass::text t,
        ARRAY(SELECT attname::text FROM pg_attribute a WHERE a.attrelid=conrelid AND a.attnum=ANY(conkey))
          cols,
        ARRAY(SELECT a.attname::text FROM pg_index i JOIN pg_attribute a
          ON a.attrelid=i.indrelid AND a.attnum=i.indkey[0] 
          WHERE i.indrelid=conrelid AND i.indpred IS NULL) lead
      FROM pg_constraint WHERE contype='f'""")
    bad = []
    for r in rows:
        cols = set(r["cols"])
        own = cols - {"company_id", "group_id", "plant_id"} or cols - {"company_id", "group_id"} or cols
        if not own & set(r["lead"]):
            bad.append((r["t"], r["cols"]))
    assert bad == []


async def test_update_and_insert_checks_are_the_same(su: asyncpg.Connection) -> None:
    """Insert denials can come from a trigger first, so prove that the policy would refuse as well."""
    rows = await su.fetch("SELECT tablename t, policyname p, qual, with_check w FROM pg_policies")
    by = {(r["t"], r["p"]): r for r in rows}
    for table in UPDATABLE:
        update = by[(table, "p_update")]
        assert update["qual"] == update["w"], table
        if table != "template_submissions":
            assert by[(table, "p_insert")]["w"] == update["w"], table
    open_policies = [r["t"] for r in rows if r["p"] != "p_definer" and "true" in (r["qual"], r["w"])]
    assert open_policies == []


async def test_money_has_two_decimals(su: asyncpg.Connection) -> None:
    rows = await su.fetch(
        "SELECT column_name c, numeric_precision p, numeric_scale s FROM information_schema.columns"
        " WHERE table_schema='public' AND data_type='numeric'"
    )
    assert {(r["p"], r["s"]) for r in rows if r["c"] != "quantity"} == {(18, 2)}


# --- tenant isolation -------------------------------------------------------------------------------


@every_company_table
async def test_company_sees_only_itself(cat: Catalogue, table: str) -> None:
    me = cat.cells[0][0]
    async with company(cat, me[0]) as db:
        assert await visible(db, table, all_cells(cat)) == {c.id(table) for c in me}
    async with as_tier("") as db:
        assert await db.fetchval(f"SELECT count(*) FROM {table}") == 0


@every_company_table
async def test_group_sees_only_its_companies(cat: Catalogue, table: str) -> None:
    mine = [c for co in cat.cells[0] for c in co] if RULES.get(table, USUAL).group_read else []
    async with group(cat, 0) as db:
        assert await visible(db, table, all_cells(cat)) == {c.id(table) for c in mine}


@every_company_table
async def test_company_writes_only_itself(cat: Catalogue, table: str) -> None:
    rule, me = RULES.get(table, USUAL), cat.cells[0][0][0]
    async with company(cat, me) as db:
        assert await may_insert(db, cat, table, me) == (rule.insert and rule.company_write)
        assert await may_update(db, table, me) == (rule.update and rule.company_write)
        for other in (cat.cells[0][1][0], cat.cells[1][0][0]):
            assert not await may_insert(db, cat, table, other)
            assert not await may_update(db, table, other)
        with pytest.raises(DENIED):
            await db.execute(f"DELETE FROM {table}")


@every_company_table
async def test_group_writes_only_its_companies(cat: Catalogue, table: str) -> None:
    rule = RULES.get(table, USUAL)
    async with group(cat, 0) as db:
        for mine in (cat.cells[0][0][0], cat.cells[0][1][0]):
            assert await may_insert(db, cat, table, mine) == (rule.insert and rule.group_read)
            assert await may_update(db, table, mine) == (rule.update and rule.group_read)
        assert not await may_insert(db, cat, table, cat.cells[1][0][0])
        assert not await may_update(db, table, cat.cells[1][0][0])


@pytest.mark.parametrize("table", GROUP_WRITES)
async def test_row_cannot_point_at_another_company(
    su: asyncpg.Connection, cat: Catalogue, table: str
) -> None:
    """The group may write both companies, so only the keys and triggers can refuse this."""
    parents = await su.fetch(
        "SELECT a.attname c, confrelid::regclass::text p FROM pg_constraint"
        " CROSS JOIN LATERAL unnest(conkey, confkey) AS u(x, y)"
        " JOIN pg_attribute a ON a.attrelid=conrelid AND a.attnum=u.x"
        " JOIN pg_attribute f ON f.attrelid=confrelid AND f.attnum=u.y"
        " WHERE contype='f' AND conrelid=$1::text::regclass AND array_length(conkey,1)>1 AND f.attname='id'"
        " AND a.attname<>'company_id'",
        table,
    )
    copied = await su.fetchval(
        "SELECT count(*) FROM pg_trigger WHERE tgrelid=$1::text::regclass"
        " AND tgname IN ('trg_plant','trg_ref')",
        table,
    )
    here, sibling = cat.cells[0][0][0], cat.cells[0][1][0]
    # Soft deleted rows are outside the unique indexes, so a duplicate cannot hide a missing key.
    async with group(cat, 0) as db:
        async with db.transaction():
            own = {**cat.row(table, here), "deleted_at": SOON}
            await insert(db, table, own | ({"given_by": cat.group_admins[0]} if "given_by" in own else {}))
        for parent in parents:
            if parent["c"] == "plant_id" and copied:
                continue  # overwritten from the parent: see test_plant_is_copied_from_the_parent
            row = {**cat.row(table, here), "deleted_at": SOON, parent["c"]: sibling.id(parent["p"])}
            with pytest.raises((asyncpg.ForeignKeyViolationError, DENIED)):
                async with db.transaction():
                    await insert(db, table, row)


@pytest.mark.parametrize("table", GROUP_WRITES)
async def test_row_cannot_move_to_another_company(cat: Catalogue, table: str) -> None:
    here, sibling = cat.cells[0][0][0], cat.cells[0][1][0]
    async with group(cat, 0) as db:
        with pytest.raises(asyncpg.RaiseError):
            await db.execute(f"UPDATE {table} SET company_id=$2 WHERE id=$1", here.id(table), sibling.company)


# --- platform and support grants --------------------------------------------------------------------


@every_company_table
async def test_platform_without_a_grant(cat: Catalogue, table: str) -> None:
    rule, cell = RULES.get(table, USUAL), cat.cells[0][0][0]
    async with platform(cat) as db:
        seen = await visible(db, table, all_cells(cat))
        if rule.platform_needs_grant:
            assert seen == set()
            assert not await may_insert(db, cat, table, cell)
            assert not await may_update(db, table, cell)
        else:
            assert len(seen) == 8


@pytest.mark.parametrize("table", GRANTED)
async def test_platform_with_a_read_grant(su: asyncpg.Connection, cat: Catalogue, table: str) -> None:
    cells = cat.cells[0][0]
    async with support(su, cells[0], "read_only"), platform(cat) as db:
        assert await visible(db, table, all_cells(cat)) == {c.id(table) for c in cells}
        assert not await may_insert(db, cat, table, cells[0])
        assert not await may_update(db, table, cells[0])


@pytest.mark.parametrize("table", GRANTED)
async def test_platform_with_a_write_grant(su: asyncpg.Connection, cat: Catalogue, table: str) -> None:
    rule, cell = RULES.get(table, USUAL), cat.cells[0][0][0]
    async with support(su, cell, "read_write"), platform(cat) as db:
        assert await may_insert(db, cat, table, cell) == rule.insert
        assert await may_update(db, table, cell) == rule.update
        assert not await may_insert(db, cat, table, cat.cells[0][1][0])
        assert not await may_update(db, table, cat.cells[0][1][0])
        with pytest.raises(DENIED):
            await db.execute(f"DELETE FROM {table}")


@pytest.mark.parametrize("end", ["expired", "revoked"])
async def test_platform_loses_every_table_at_once(su: asyncpg.Connection, cat: Catalogue, end: str) -> None:
    cell = cat.cells[0][0][0]
    lasts = "3 seconds" if end == "expired" else "1 day"
    async with support(su, cell, "read_write", whole_group=True, lasts=lasts) as gid, platform(cat) as db:
        for table in GRANTED:
            assert len(await visible(db, table, all_cells(cat))) == 4, table
        if end == "expired":
            await asyncio.sleep(3)
        else:
            await su.execute("UPDATE support_grants SET revoked_at=now() WHERE id=$1", gid)
        for table in GRANTED:
            assert await visible(db, table, all_cells(cat)) == set(), table
            assert not await may_update(db, table, cell), table


# --- plants -----------------------------------------------------------------------------------------


async def test_plant_limits(cat: Catalogue) -> None:
    """One plant allowed: the other plant of the same company is out of reach in every plant table."""
    mine, other = cat.cells[0][0]
    tables = [t for t in COMPANY_TABLES if t in cat.plant_tables or t in VIA_POLICY]
    assert len(tables) > 25
    for plants, cells in ((f"{{{mine.id('plants')}}}", [mine]), ("{}", []), ("", [])):
        async with company(cat, mine, plants) as db:
            for table in tables:
                own = {"user_plants", "reminders"}  # a person always sees their own
                want = {c.id(table) for c in (cells or ([mine] if table in own else []))}
                assert await visible(db, table, [mine, other]) == want, table
                assert not await may_insert(db, cat, table, other), table
                assert not await may_update(db, table, other), table
                if cells and table not in VIA_POLICY | {"plants"}:
                    rule = RULES.get(table, USUAL)
                    assert await may_insert(db, cat, table, mine), table
                    assert await may_update(db, table, mine) == rule.update, table


async def test_plant_is_copied_from_the_parent(su: asyncpg.Connection, cat: Catalogue) -> None:
    """Threat model G-8: the caller cannot choose the plant of a claim, document, query or claim document."""
    rows = await su.fetch(
        "SELECT tgrelid::regclass::text t FROM pg_trigger WHERE tgname IN ('trg_plant','trg_ref')"
    )
    tables = {r["t"] for r in rows}
    assert tables >= {"claims", "documents", "queries", "claim_documents"}
    right, wrong = cat.cells[0][0]
    for table in sorted(tables - {"claims"}):  # one claim per incident and policy: checked below
        row = {**cat.row(table, right), "plant_id": wrong.id("plants")}
        async with company(cat, right) as db:
            try:
                await insert(db, table, row)
            except asyncpg.UniqueViolationError:
                continue
            stored = await db.fetchval(f"SELECT plant_id FROM {table} WHERE id=$1", row["id"])
            assert stored == right.id("plants"), table
    for cell in all_cells(cat):
        stored = await su.fetchval("SELECT plant_id FROM claims WHERE id=$1", cell.id("claims"))
        assert stored == cell.id("plants")


async def test_plant_reporter_cannot_change_policies(cat: Catalogue) -> None:
    mine = cat.cells[0][0][0]
    async with company(cat, mine, f"{{{mine.id('plants')}}}") as db:
        for table in sorted(VIA_POLICY):
            assert not await may_insert(db, cat, table, mine)
            assert not await may_update(db, table, mine)


async def test_company_wide_rows_are_hidden_from_plant_users(su: asyncpg.Connection, cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    doc = {**cat.row("documents", cell), "owner_type": "company", "owner_id": cell.company, "plant_id": None}
    run = {**cat.row("sync_runs", cell), "plant_id": None}
    pdf = {**cat.row("generated_pdfs", cell), "entity_type": "company", "entity_id": cell.company}
    pdf["plant_id"] = None
    feed = {**cat.row("erp_connections", cell), "plant_id": None}
    rows: dict[str, Row] = {
        "documents": doc,
        "sync_runs": run,
        "generated_pdfs": pdf,
        "erp_connections": feed,
    }
    for table, row in rows.items():
        await insert(su, table, row)
        sql = f"SELECT count(*) FROM {table} WHERE id=$1"
        async with company(cat, cell) as db:
            assert await db.fetchval(sql, row["id"]) == 1
        async with company(cat, cell, f"{{{cell.id('plants')}}}") as db:
            assert await db.fetchval(sql, row["id"]) == 0, table


# --- shared, personal and locked tables -------------------------------------------------------------


@pytest.mark.parametrize("table", LIBRARY)
async def test_library_is_read_by_all_and_written_by_platform(cat: Catalogue, table: str) -> None:
    cell = cat.cells[0][0][0]
    count = f"SELECT count(*) FROM {table} WHERE id=$1"
    update = f"UPDATE {table} SET id=id WHERE id=$1"

    async def add(db: asyncpg.Connection) -> None:
        async with db.transaction():
            row = LIBRARY[table](cat.lib)
            if table == "template_versions":
                row["status"] = "pending"
            await insert(db, table, row)

    for session in (company(cat, cell), group(cat, 0)):
        async with session as db:
            assert await db.fetchval(count, cat.lib[table]) == 1
            assert await db.execute(update, cat.lib[table]) == "UPDATE 0"
            with pytest.raises(DENIED):
                await add(db)
    async with platform(cat) as db:
        assert await db.fetchval(count, cat.lib[table]) == 1
        assert await db.execute(update, cat.lib[table]) == "UPDATE 1"
        if table in ("retention_rules", "templates", "timeline_defaults"):
            with pytest.raises(asyncpg.UniqueViolationError):
                await add(db)
        else:
            await add(db)
        with pytest.raises(DENIED):
            await db.execute(f"DELETE FROM {table}")
    async with as_tier("") as db:
        assert await db.fetchval(f"SELECT count(*) FROM {table}") == 0


@pytest.mark.parametrize("table", PERSONAL)
async def test_personal_rows_belong_to_one_person(su: asyncpg.Connection, cat: Catalogue, table: str) -> None:
    me, mate = cat.cells[0][0]
    row = {"id": uuid4(), "user_id": me.id("users"), **PERSONAL[table]()}
    await insert(su, table, row)
    count, update = f"SELECT count(*) FROM {table}", f"UPDATE {table} SET id=id WHERE id=$1"
    async with company(cat, me) as db:
        assert await db.fetchval(f"{count} WHERE id=$1", row["id"]) == 1
        assert await db.execute(update, row["id"]) == "UPDATE 1"
        with pytest.raises(DENIED):
            await db.execute(f"DELETE FROM {table}")
    async with support(su, me, "read_write"):
        for session in (company(cat, mate), group(cat, 0), platform(cat)):
            async with session as db:
                assert await db.fetchval(f"{count} WHERE id=$1", row["id"]) == 0
                assert await db.execute(update, row["id"]) == "UPDATE 0"
                if table != "notifications":
                    with pytest.raises(DENIED):
                        await insert(db, table, {"user_id": me.id("users"), **PERSONAL[table]()})


async def test_locked_tables(cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    async with platform(cat) as db:
        assert await db.fetchval("SELECT count(*) FROM permissions") == 12
    for sql in (
        "INSERT INTO permissions(code,description) VALUES('a','b')",
        "UPDATE permissions SET description='b'",
        "SELECT * FROM number_counters",
        "UPDATE number_counters SET last_no=1",
        "UPDATE data_keys SET scope='group'",
    ):
        for session in (company(cat, cell), platform(cat)):
            async with session as db:
                with pytest.raises(DENIED):
                    await db.execute(sql)


async def test_data_keys_follow_company_access(su: asyncpg.Connection, cat: Catalogue) -> None:
    me, sibling = cat.cells[0][0][0], cat.cells[0][1][0]
    sql = "INSERT INTO data_keys(scope,scope_id,wrapped_key) VALUES('company',$1,'k')"
    await su.execute(sql, sibling.company)
    read = "SELECT count(*) FROM data_keys WHERE scope_id=$1"
    async with company(cat, me) as db:
        await db.execute(sql, me.company)
        assert await db.fetchval(read, sibling.company) == 0
        with pytest.raises(DENIED):
            await db.execute(sql, cat.cells[1][0][0].company)
    async with platform(cat) as db:
        assert await db.fetchval(read, sibling.company) == 0
