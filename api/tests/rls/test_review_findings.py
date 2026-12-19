"""One group of tests per finding of the code review of 482fcec (DECISIONS D-019 to D-022).

Findings 4 and 10 are tested in test_access.py and test_every_table.py.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import asyncpg
import pytest

from app.core.keys import PLATFORM_SCOPE_ID
from tests.rls.catalogue import Catalogue, Cell, Row, insert
from tests.rls.test_access import GONE, add_user
from tests.rls.test_base_rls import World, as_tier, world
from tests.rls.test_every_table import cat, company, platform, support

__all__ = ["cat", "world"]
DENIED = asyncpg.InsufficientPrivilegeError
REFUSED = (asyncpg.RaiseError, asyncpg.CheckViolationError, DENIED)


async def refused(db: asyncpg.Connection, sql: str, *args: object) -> None:
    with pytest.raises(REFUSED):
        async with db.transaction():
            await db.execute(sql, *args)


@asynccontextmanager
async def member(
    cell: Cell, user: UUID | None = None, plants: str = "*"
) -> AsyncIterator[asyncpg.Connection]:
    """A company user without admin rights."""
    uid = user or cell.id("users")
    async with as_tier("company", cell.group, cell.company, plants, uid, admin=False) as db:
        yield db


def only(cell: Cell) -> str:
    return f"{{{cell.id('plants')}}}"


# --- 1: two people per claim pack ---------------------------------------------------------------------

PREPARE = "UPDATE claims SET submission_pack_sha256=$2 WHERE id=$1"
APPROVE = "UPDATE claims SET submission_approved_by=app_user_id(), submission_approved_at=now() WHERE id=$1"
PACK = (
    "SELECT submission_prepared_by p, submission_approved_by a, submission_approved_at t"
    " FROM claims WHERE id=$1"
)


async def test_01_preparer_cannot_approve_by_changing_the_hash(
    su: asyncpg.Connection, cat: Catalogue
) -> None:
    cell = cat.cells[0][0][0]
    claim, ann = cell.id("claims"), cell.id("users")
    bob = await add_user(su, "company", cell.group, cell.company)
    async with as_tier("company", cell.group, cell.company, user=ann) as db:
        await db.execute(PREPARE, claim, b"one")
        assert tuple(await db.fetchrow(PACK, claim)) == (ann, None, None)
        await refused(db, APPROVE, claim)
        # The reported bypass: name somebody else as preparer, with a new hash, and approve.
        await refused(
            db,
            "UPDATE claims SET submission_pack_sha256='two', submission_prepared_by=NULL,"
            " submission_approved_by=app_user_id(), submission_approved_at=now() WHERE id=$1",
            claim,
        )
        await refused(db, "UPDATE claims SET submission_prepared_by=NULL WHERE id=$1", claim)
        await db.execute("SELECT set_config('app.user_id',$1,true)", str(bob))
        await refused(db, "UPDATE claims SET submission_prepared_by=$2 WHERE id=$1", claim, bob)
        await db.execute(APPROVE, claim)
        row = await db.fetchrow(PACK, claim)
        assert (row["p"], row["a"]) == (ann, bob) and row["t"]


async def test_01_new_pack_voids_the_approval(su: asyncpg.Connection, cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    claim, ann = cell.id("claims"), cell.id("users")
    bob = await add_user(su, "company", cell.group, cell.company)
    async with as_tier("company", cell.group, cell.company, user=ann) as db:
        await db.execute(PREPARE, claim, b"one")
        await db.execute("SELECT set_config('app.user_id',$1,true)", str(bob))
        await db.execute(APPROVE, claim)
        await db.execute(PREPARE, claim, b"two")
        assert tuple(await db.fetchrow(PACK, claim)) == (bob, None, None)
        await refused(db, APPROVE, claim)
        await db.execute("UPDATE claims SET side='with_us' WHERE id=$1", claim)


async def test_01_pack_columns_need_a_person(su: asyncpg.Connection, cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    async with as_tier("company", cell.group, cell.company) as db:
        await db.execute("SELECT set_config('app.user_id','',true)")
        await refused(db, PREPARE, cell.id("claims"), b"one")
        await db.execute("UPDATE claims SET side='with_us' WHERE id=$1", cell.id("claims"))
        row = {**cat.row("claims", cell), "deleted_at": datetime.now(UTC)}
        with pytest.raises(REFUSED):
            await insert(db, "claims", {**row, "submission_pack_sha256": b"x"})


# --- 3: data keys -------------------------------------------------------------------------------------

KEY = "INSERT INTO data_keys(scope,scope_id,wrapped_key) VALUES($1,$2,'k')"


async def test_03_data_keys_are_created_only_in_scope(su: asyncpg.Connection, world: World) -> None:
    g, c, other_g, other_c = world.g[0], world.c[0][0], world.g[1], world.c[1][0]
    async with as_tier("platform") as db:
        for scope, ident in (
            ("company", c), ("company", uuid4()), ("group", uuid4()), ("platform", uuid4()), ("group", c),
        ):  # fmt: skip
            await refused(db, KEY, scope, ident)
        await db.execute(KEY, "group", g)
    cell = Cell(g, c, True, {})
    async with support(su, cell, "read_only"), as_tier("platform") as db:
        await refused(db, KEY, "company", c)
    async with support(su, cell, "read_write"), as_tier("platform") as db:
        await db.execute(KEY, "company", c)
        await refused(db, KEY, "company", world.c[0][1])
    async with as_tier("group", g) as db:
        await db.execute(KEY, "group", g)
        await db.execute(KEY, "company", c)
        for scope, ident in (("group", other_g), ("company", other_c), ("platform", PLATFORM_SCOPE_ID)):
            await refused(db, KEY, scope, ident)
    async with as_tier("company", g, c) as db:
        await db.execute(KEY, "company", c)
        for scope, ident in (("group", g), ("company", world.c[0][1]), ("platform", PLATFORM_SCOPE_ID)):
            await refused(db, KEY, scope, ident)


async def test_03_platform_key_has_one_fixed_id(su: asyncpg.Connection) -> None:
    async with as_tier("platform") as db:
        await db.execute(KEY + " ON CONFLICT DO NOTHING", "platform", PLATFORM_SCOPE_ID)
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute(KEY, "platform", uuid4())
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute(KEY, "company", PLATFORM_SCOPE_ID)


async def test_03_company_user_cannot_read_the_group_key(su: asyncpg.Connection, world: World) -> None:
    await su.execute(KEY, "group", world.g[0])
    sql = "SELECT count(*) FROM data_keys WHERE scope_id=$1"
    async with as_tier("company", world.g[0], world.c[0][0]) as db:
        assert await db.fetchval(sql, world.g[0]) == 0
    async with as_tier("group", world.g[0]) as db:
        assert await db.fetchval(sql, world.g[0]) == 1


# --- 5: coverage lines --------------------------------------------------------------------------------


async def test_05_reporter_cannot_open_a_hidden_policy(cat: Catalogue) -> None:
    mine, hidden = cat.cells[0][0]
    line: Row = {**cat.row("policy_coverage", mine), "policy_id": hidden.id("policies")}
    async with company(cat, mine, only(mine)) as db:
        sql = "SELECT count(*) FROM policies WHERE id=$1"
        assert await db.fetchval(sql, hidden.id("policies")) == 0
        with pytest.raises(DENIED):
            async with db.transaction():
                await insert(db, "policy_coverage", line)
        assert await db.fetchval(sql, hidden.id("policies")) == 0
        done = await db.execute(
            "UPDATE policy_coverage SET policy_id=$2 WHERE id=$1",
            mine.id("policy_coverage"),
            hidden.id("policies"),
        )
        assert done == "UPDATE 0"


# --- 6 and 13: audit log ------------------------------------------------------------------------------


async def test_06_audit_is_for_unrestricted_admins(su: asyncpg.Connection, cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    add = (
        "INSERT INTO audit_log(actor_id,actor_tier,group_id,company_id,action,entity_type)"
        " VALUES(app_user_id(),'company',$1,$2,'update','claims')"
    )
    count = "SELECT count(*) FROM audit_log"
    async with company(cat, cell) as db:
        await db.execute(add, cell.group, cell.company)
        assert await db.fetchval(count) > 0
    async with company(cat, cell, only(cell)) as db:
        await db.execute(add, cell.group, cell.company)
        assert await db.fetchval(count) == 0
    async with member(cell) as db:
        await db.execute(add, cell.group, cell.company)
        assert await db.fetchval(count) == 0


async def test_13_platform_audit_read_is_fast(su: asyncpg.Connection, cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    async with su.transaction():
        await su.execute(
            "INSERT INTO audit_log(actor_tier,group_id,company_id,action,entity_type,request_id)"
            " SELECT 'company',$1,$2,'bulk.row','claims',gen_random_uuid() FROM generate_series(1,50000)",
            cell.group,
            cell.company,
        )
    await su.execute("ANALYZE audit_log")
    async with support(su, cell, "read_only"), platform(cat) as db:
        start = time.perf_counter()
        assert await db.fetchval("SELECT count(*) FROM audit_log WHERE action='bulk.row'") == 50000
        assert time.perf_counter() - start < 0.5
    async with platform(cat) as db:
        assert await db.fetchval("SELECT count(*) FROM audit_log WHERE action='bulk.row'") == 0


# --- 7: secrets ---------------------------------------------------------------------------------------

SECRETS = {
    "users": ("password_hash", "totp_secret_enc"),
    "recovery_codes": ("code_hash",),
    "refresh_tokens": ("token_hash",),
    "invites": ("token_hash",),
    "secure_links": ("token_hash", "otp_hash"),
}


async def test_07_secret_columns_are_not_readable(su: asyncpg.Connection, cat: Catalogue) -> None:
    for role in ("app_user", "app_worker"):
        for table, columns in SECRETS.items():
            for col in columns:
                readable = "SELECT has_column_privilege($1,$2,$3,'SELECT')"
                assert not await su.fetchval(readable, role, table, col), f"{role} {table}.{col}"
                async with as_tier("company", *_scope(cat), role=role) as db:
                    with pytest.raises(DENIED):
                        await db.execute(f"SELECT {col} FROM {table}")
            others = cat.columns[table] - set(columns)
            for col in others:
                assert await su.fetchval("SELECT has_column_privilege($1,$2,$3,'SELECT')", role, table, col)


def _scope(cat: Catalogue) -> tuple[UUID, UUID]:
    return cat.cells[0][0][0].group, cat.cells[0][0][0].company


async def test_07_every_hash_and_secret_column_is_listed(cat: Catalogue) -> None:
    named = {
        (t, c) for t, cols in cat.columns.items() for c in cols if c.endswith("_hash") or "secret_enc" in c
    }
    assert named == {(t, c) for t, cols in SECRETS.items() for c in cols}


async def test_07_own_secrets_only(su: asyncpg.Connection, cat: Catalogue) -> None:
    me, mate = cat.cells[0][0]
    for cell, secret in ((me, "mine"), (mate, "theirs")):
        await su.execute(
            "UPDATE users SET password_hash=$2, totp_secret_enc='t' WHERE id=$1", cell.id("users"), secret
        )
    async with member(me) as db:
        rows = await db.fetch("SELECT * FROM fn_auth_own_secrets()")
        assert [tuple(r) for r in rows] == [("mine", b"t")]
    async with as_tier("") as db:
        await db.execute("SELECT set_config('app.user_id','',true)")
        assert await db.fetch("SELECT * FROM fn_auth_own_secrets()") == []


async def test_07_recovery_code_is_the_owners_and_single_use(su: asyncpg.Connection, cat: Catalogue) -> None:
    me, mate = cat.cells[0][0]
    code = uuid4().bytes
    await insert(su, "recovery_codes", {"user_id": me.id("users"), "code_hash": code})
    use = "SELECT fn_auth_use_recovery_code($1)"
    async with member(mate) as db:
        assert await db.fetchval(use, code) is False
    async with member(me) as db:
        assert await db.fetchval(use, uuid4().bytes) is False
        assert [await db.fetchval(use, code) for _ in range(2)] == [True, False]


async def test_07_lookup_answers_only_before_sign_in(su: asyncpg.Connection, world: World) -> None:
    g, c, mail = world.g[0], world.c[0][0], uuid4().bytes
    uid = await add_user(su, "company", g, c, mail=mail)
    other = await add_user(su, "company", g, world.c[0][1])
    look, alias = "SELECT * FROM fn_auth_lookup('company',$1,$2)", c.hex[:10].upper()
    async with as_tier("") as db:
        assert len(await db.fetch(look, alias, mail)) == 1
        assert len(await db.fetch("SELECT * FROM fn_auth_user($1)", uid)) == 1
    for tier, group_id, company_id in (("platform", None, None), ("group", g, None), ("company", g, c)):
        async with as_tier(tier, group_id, company_id) as db:
            assert await db.fetch(look, alias, mail) == []
            assert await db.fetch("SELECT * FROM fn_auth_user($1)", other) == []
            assert await db.fetchval("SELECT fn_auth_session_state($1)", other) == "user_inactive"


async def test_07_link_code_is_checked_in_the_database(su: asyncpg.Connection, cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    token = uuid4().bytes
    row = {**cat.row("secure_links", cell), "token_hash": token, "otp_hash": b"good"}
    await insert(su, "secure_links", {**row, "otp_expires_at": datetime.now(UTC) + timedelta(minutes=9)})
    use = "SELECT fn_link_use_code($1,$2)"
    async with as_tier("") as db:
        assert [await db.fetchval(use, token, c) for c in (b"bad", b"good", b"good")] == [False, True, False]
    async with as_tier("") as db:
        assert not any([await db.fetchval(use, token, b"bad") for _ in range(7)])
        assert await db.fetchval(use, token, b"good") is False  # five wrong tries end the link


# --- 8: admin rights in the database ------------------------------------------------------------------

ADMIN_TABLES = ("users", "invites", "roles", "role_permissions", "user_roles", "user_plants")


@pytest.mark.parametrize("role", ["app_user", "app_worker"])
async def test_08_only_admins_write_access_tables(cat: Catalogue, role: str) -> None:
    cell, mate = cat.cells[0][0]
    for table in ADMIN_TABLES:
        for admin in (True, False):
            async with as_tier(
                "company", cell.group, cell.company, user=cell.id("users"), admin=admin, role=role
            ) as db:
                assert len(await db.fetch(f"SELECT id FROM {table} LIMIT 1")) == 1
                done = await db.execute(f"UPDATE {table} SET id=id WHERE id=$1", mate.id(table))
                assert done == ("UPDATE 1" if admin else "UPDATE 0"), table
                try:
                    async with db.transaction():
                        await insert(db, table, cat.row(table, cell))
                    allowed = True
                except asyncpg.UniqueViolationError:
                    allowed = True
                except DENIED:
                    allowed = False
                assert allowed == admin, table


async def test_08_only_admins_open_support_access(su: asyncpg.Connection, cat: Catalogue) -> None:
    cell = cat.cells[0][0][0]
    sql = (
        "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason)"
        " VALUES('company',$1,$2,'read_only',now()+interval '1 day','x')"
    )
    async with company(cat, cell) as db:
        await db.execute(sql, cell.group, cell.company)
    async with support(su, cell, "read_only") as gid, member(cell) as db:
        with pytest.raises(DENIED):
            async with db.transaction():
                await db.execute(sql, cell.group, cell.company)
        assert await db.execute("UPDATE support_grants SET revoked_at=now() WHERE id=$1", gid) == "UPDATE 0"


async def test_08_own_account_path(su: asyncpg.Connection, world: World) -> None:
    g, c = world.g[0], world.c[0][0]
    await add_user(su, "company", g, c)
    me = await add_user(su, "company", g, c, admin=False, status="invited")
    mine = "UPDATE users SET {} WHERE id=$1"
    async with as_tier("company", g, c, user=me, admin=False) as db:
        for allowed in (
            "name_enc='x', phone_enc='y'",
            "password_hash='p', password_changed_at=now(), status='active'",
            "totp_secret_enc='t'",
            "mfa_enabled=true, totp_last_step=5",
            "first_signin_at=now()",
            "password_hash='q', password_changed_at=now()",
        ):
            assert await db.execute(mine.format(allowed), me) == "UPDATE 1", allowed
        for barred in (
            "is_admin=true",
            "status='inactive'",
            "deleted_at=now()",
            "name_enc='z'",
            "email_enc='z', email_hmac='z'",
            "totp_secret_enc='other'",
            "first_signin_at=NULL",
            "mfa_enabled=false",
            "totp_last_step=4",
        ):
            await refused(db, mine.format(barred), me)
        assert await db.execute(GONE + " AND id=app_user_id()", me) == "UPDATE 1"  # consent withdrawal


async def test_08_admin_cannot_set_anothers_credentials(su: asyncpg.Connection, world: World) -> None:
    """Otherwise an admin could sign in as the approver."""
    g, c = world.g[0], world.c[0][0]
    boss, approver = await add_user(su, "company", g, c), await add_user(su, "company", g, c)
    await su.execute(
        "UPDATE users SET totp_secret_enc='t', mfa_enabled=true, totp_last_step=9 WHERE id=$1", approver
    )
    async with as_tier("company", g, c, user=boss) as db:
        for change in ("password_hash='mine'", "totp_secret_enc='mine'", "totp_last_step=NULL"):
            await refused(db, f"UPDATE users SET {change} WHERE id=$1", approver)
        done = await db.execute(
            "UPDATE users SET password_hash=NULL, totp_secret_enc=NULL, mfa_enabled=false,"
            " totp_last_step=NULL, status='invited' WHERE id=$1",
            approver,
        )
        assert done == "UPDATE 1"
        await refused(db, "UPDATE users SET status='active' WHERE id=$1", approver)
        with pytest.raises(DENIED):
            await db.execute(
                "INSERT INTO users"
                "(tier,group_id,company_id,status,name_enc,email_enc,email_hmac,password_hash)"
                " VALUES('company',$1,$2,'active','n','e','h','mine')",
                g,
                c,
            )


async def test_08_own_invites(su: asyncpg.Connection, world: World) -> None:
    g, c = world.g[0], world.c[0][0]
    me, mate = await add_user(su, "company", g, c, admin=False), await add_user(su, "company", g, c)
    add = (
        "INSERT INTO invites(user_id,purpose,token_hash,expires_at)"
        " VALUES($1,$2,$3,now()+interval '20 minutes') RETURNING id"
    )
    async with as_tier("company", g, c, user=me, admin=False) as db:
        link = await db.fetchval(add, me, "password_reset", uuid4().bytes)
        for user, purpose in ((me, "invite"), (mate, "password_reset")):
            await refused(db, add, user, purpose, uuid4().bytes)
        await refused(db, "UPDATE invites SET expires_at=now()+interval '29 minutes' WHERE id=$1", link)
        assert await db.execute("UPDATE invites SET used_at=now() WHERE id=$1", link) == "UPDATE 1"
        await refused(db, "UPDATE invites SET used_at=NULL WHERE id=$1", link)


async def test_08_reset_links_last_30_minutes(su: asyncpg.Connection, world: World) -> None:
    uid = await add_user(su, "company", world.g[0], world.c[0][0])
    sql = (
        "INSERT INTO invites(user_id,purpose,token_hash,expires_at) VALUES($1,$2,$3,now()+$4::text::interval)"
    )
    await su.execute(sql, uid, "password_reset", uuid4().bytes, "30 minutes")
    await su.execute(sql, uid, "invite", uuid4().bytes, "72 hours")
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute(sql, uid, "password_reset", uuid4().bytes, "31 minutes")


# --- 12: documents of another plant -------------------------------------------------------------------


@pytest.mark.parametrize(
    "table",
    ["claim_documents", "secure_link_documents", "email_attachments", "link_access_log", "generated_pdfs"],
)
async def test_12_document_must_be_of_the_same_plant(cat: Catalogue, table: str) -> None:
    here, there = cat.cells[0][0]
    async with company(cat, here) as db:
        row = {**cat.row(table, here), "document_id": there.id("documents")}
        with pytest.raises(DENIED):
            async with db.transaction():
                await insert(db, table, row)
        if table != "link_access_log":
            await refused(
                db,
                f"UPDATE {table} SET document_id=$2 WHERE id=$1",
                here.id(table),
                there.id("documents"),
            )
        policy_file = {
            **cat.row("documents", here),
            "owner_type": "policy",
            "owner_id": here.id("policies"),
            "plant_id": None,
        }
        await insert(db, "documents", policy_file)
        await insert(db, table, {**cat.row(table, here), "document_id": policy_file["id"]})


# --- 14: consent names the record it is about ---------------------------------------------------------


async def test_14_consent_record_is_the_person(cat: Catalogue) -> None:
    me, other = cat.cells[0][0][0], cat.cells[1][0][0]
    base = {**cat.row("consent_records", me), "given_by": me.id("users")}
    async with company(cat, me) as db:
        await insert(db, "consent_records", base)
        for change in (
            {"record_id": uuid4()},
            {"record_id": other.id("claim_contacts")},
            {"record_type": "users"},
            {"record_type": "users", "record_id": me.id("users")},
        ):
            with pytest.raises(REFUSED):
                async with db.transaction():
                    await insert(db, "consent_records", {**base, "id": uuid4(), **change})


# --- 16: code sends -----------------------------------------------------------------------------------


async def test_16_code_sends_cannot_be_reset(su: asyncpg.Connection, cat: Catalogue) -> None:
    row = {**cat.row("secure_links", cat.cells[0][0][0]), "otp_sends": 5}
    await insert(su, "secure_links", row)
    with pytest.raises(asyncpg.RaiseError):
        await su.execute("UPDATE secure_links SET otp_sends=0 WHERE id=$1", row["id"])


# --- 17: function rights ------------------------------------------------------------------------------


async def test_17_no_function_is_open_to_public(su: asyncpg.Connection) -> None:
    rows = await su.fetch(
        "SELECT proname FROM pg_proc WHERE pronamespace='public'::regnamespace"
        " AND has_function_privilege('public', oid, 'EXECUTE')"
    )
    assert [r["proname"] for r in rows] == []


# --- 18: a deleted company is closed to support -------------------------------------------------------


async def test_18_deleted_company_is_hidden_from_support(su: asyncpg.Connection, world: World) -> None:
    g, c = world.g[0], world.c[0][0]
    cell = Cell(g, c, True, {})
    sql = "SELECT fn_can_read_company($1) OR $1 = ANY (fn_readable_companies())"
    for whole_group in (False, True):
        async with support(su, cell, "read_write", whole_group=whole_group):
            async with as_tier("platform") as db:
                assert await db.fetchval(sql, c)
            await su.execute("UPDATE companies SET deleted_at=now() WHERE id=$1", c)
            async with as_tier("platform") as db:
                assert not await db.fetchval(sql, c)
            async with as_tier("group", g) as db:  # its group can still restore it
                assert await db.fetchval(sql, c)
            await su.execute("UPDATE companies SET deleted_at=NULL WHERE id=$1", c)


# --- also asked for -----------------------------------------------------------------------------------


async def test_19_contact_anonymisation_is_recorded(su: asyncpg.Connection, cat: Catalogue) -> None:
    contact = cat.cells[0][0][1].id("claim_contacts")
    await su.execute("UPDATE claim_contacts SET email_enc='e' WHERE id=$1", contact)
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute("UPDATE claim_contacts SET anonymised_at=now() WHERE id=$1", contact)
    await su.execute("UPDATE claim_contacts SET anonymised_at=now(), email_enc=NULL WHERE id=$1", contact)


async def test_19_shared_template_holds_no_free_text(su: asyncpg.Connection, cat: Catalogue) -> None:
    assert "review_note" not in cat.columns["template_versions"]
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute(
            "UPDATE template_versions SET file_name='Acme Steel claim form.pdf' WHERE id=$1",
            cat.lib["template_versions"],
        )


async def test_19_recovery_code_hash_is_bytes(su: asyncpg.Connection) -> None:
    kind = await su.fetchval(
        "SELECT udt_name FROM information_schema.columns"
        " WHERE table_name='recovery_codes' AND column_name='code_hash'"
    )
    assert kind == "bytea"


@pytest.mark.parametrize(
    ("table", "sql", "args"),
    [
        (
            "allowed_email_domains",
            "UPDATE allowed_email_domains SET domain='changed.example' WHERE id=$1",
            (),
        ),
        ("allowed_email_domains", "UPDATE allowed_email_domains SET deleted_at=now() WHERE id=$1", ()),
        ("email_connections", "UPDATE email_connections SET status='error' WHERE id=$1", ()),
        ("email_connections", "UPDATE email_connections SET deleted_at=now() WHERE id=$1", ()),
    ],
)
async def test_d026_domain_and_mail_connection_writes_need_admin(
    cat: Catalogue, table: str, sql: str, args: tuple[object, ...]
) -> None:
    """D-026: writes also require admin rights in the database; reads do not."""
    cell = cat.cells[0][0][0]
    row = cell.id(table)
    async with as_tier("company", cell.group, cell.company, "*", cell.id("users"), admin=False) as db:
        assert await db.fetchval(f"SELECT count(*) FROM {table} WHERE id=$1", row) == 1
        assert (await db.execute(sql, row)).endswith(" 0")  # the row is not writable without admin
    async with as_tier("company", cell.group, cell.company, "*", cell.id("users"), admin=True) as db:
        assert (await db.execute(sql, row)).endswith("1")
    async with as_tier("company", cell.group, cell.company, "*", cell.id("users"), admin=False) as db:
        with pytest.raises(REFUSED):
            async with db.transaction():
                await db.execute(
                    f"INSERT INTO {table} (id, group_id, company_id) VALUES ($1,$2,$3)",
                    uuid4(), cell.group, cell.company,
                )  # fmt: skip
