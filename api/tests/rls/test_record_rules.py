"""Rules the database enforces on documents, templates, claims, links and consent."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import asyncpg
import pytest

from tests.conftest import dsn
from tests.rls.catalogue import TODAY, Catalogue, Cell, Row, build, insert
from tests.rls.test_base_rls import as_tier
from tests.rls.test_every_table import cat, company, group, platform

__all__ = ["cat"]
DENIED = asyncpg.InsufficientPrivilegeError


@pytest.fixture
async def fresh(su: asyncpg.Connection) -> AsyncIterator[Cell]:
    """A cell nobody else changes."""
    yield (await build(su)).cells[0][0][0]


async def test_production_seeds(su: asyncpg.Connection) -> None:
    for sql, want in (
        ("SELECT count(*) FROM permissions", 12),
        ("SELECT count(*) FROM policy_types WHERE code !~ '^T[0-9]'", 11),
        ("SELECT count(*) FROM policy_types WHERE NOT register_only", 3),
        ("SELECT count(*) FROM document_categories WHERE name !~ '^D[0-9]'", 15),
        ("SELECT count(DISTINCT feed) FROM upload_templates WHERE version=1", 3),
        ("SELECT count(DISTINCT type) FROM letter_templates WHERE version=1", 5),
        ("SELECT count(*) FROM consent_notices WHERE purpose='run_insurance_claims'", 1),
        (
            "SELECT count(*) FROM consent_notices WHERE version=1 AND effective_from IS NULL",
            1,
        ),
        ("SELECT count(*) FROM retention_rules WHERE years IS NOT NULL", 0),
    ):
        assert await su.fetchval(sql) == want, sql


async def test_numbers_are_unique_under_concurrency(su: asyncpg.Connection, fresh: Cell) -> None:
    async def report(n: int) -> str:
        conn = await asyncpg.connect(dsn("app_user"))
        try:
            async with conn.transaction():
                for k, v in (("tier", "company"), ("group_id", fresh.group), ("company_id", fresh.company)):
                    await conn.execute("SELECT set_config($1,$2,true)", f"app.{k}", str(v))
                await conn.execute("SELECT set_config('app.plant_ids','*',true)")
                no = await conn.fetchval(
                    "INSERT INTO incidents(group_id,company_id,plant_id,occurred_at,type,description_enc)"
                    " VALUES($1,$2,$3,now(),'fire','x') RETURNING incident_no",
                    fresh.group,
                    fresh.company,
                    fresh.id("plants"),
                )
                if n % 4 == 0:
                    raise LookupError
                return str(no)
        except LookupError:
            return ""
        finally:
            await conn.close()

    kept = [no for no in await asyncio.gather(*(report(n) for n in range(20))) if no]
    year = datetime.now(UTC).year
    assert len(kept) == len(set(kept)) == 15
    assert all(no.startswith(f"INC-{year}-") and len(no) == 12 for no in kept)
    await su.execute("UPDATE number_counters SET last_no=999 WHERE company_id=$1", fresh.company)
    assert await report(1) == f"INC-{year}-1000"
    assert str(await su.fetchval("SELECT claim_no FROM claims WHERE id=$1", fresh.id("claims"))).startswith(
        "CLM-"
    )
    with pytest.raises(asyncpg.RaiseError):
        await su.execute("UPDATE incidents SET incident_no='INC-1' WHERE id=$1", fresh.id("incidents"))


async def test_query_numbers_run_per_claim(su: asyncpg.Connection, fresh: Cell) -> None:
    sql = (
        "INSERT INTO queries(group_id,company_id,claim_id,raised_by_party,raised_on,description)"
        " VALUES($1,$2,$3,'insurer',$4,'d') RETURNING query_no"
    )
    got = [await su.fetchval(sql, fresh.group, fresh.company, fresh.id("claims"), TODAY) for _ in range(2)]
    assert got == ["Q2", "Q3"]


async def test_preparer_cannot_approve(su: asyncpg.Connection, fresh: Cell) -> None:
    claim, preparer, approver = fresh.id("claims"), fresh.id("users"), uuid4()
    await insert(
        su,
        "users",
        {
            "id": approver,
            "tier": "company",
            "group_id": fresh.group,
            "company_id": fresh.company,
            "status": "active",
            "name_enc": b"n",
            "email_enc": b"e",
            "email_hmac": uuid4().bytes,
        },
    )
    prepare = "UPDATE claims SET submission_prepared_by=$2, submission_pack_sha256='x' WHERE id=$1"
    approve = "UPDATE claims SET submission_approved_by=$2, submission_approved_at=now() WHERE id=$1"
    async with as_tier("company", fresh.group, fresh.company, user=preparer) as db:
        with pytest.raises(DENIED):  # prepared in someone else's name
            async with db.transaction():
                await db.execute(prepare, claim, approver)
        await db.execute(prepare, claim, preparer)
        with pytest.raises(asyncpg.CheckViolationError, match="claims_two_people"):
            async with db.transaction():
                await db.execute(approve, claim, preparer)
        with pytest.raises(DENIED):  # approved in someone else's name
            async with db.transaction():
                await db.execute(approve, claim, approver)
        await db.execute("SELECT set_config('app.user_id',$1,true)", str(approver))
        assert await db.execute(approve, claim, approver) == "UPDATE 1"


async def test_snapshot_is_frozen(su: asyncpg.Connection, cat: Catalogue) -> None:
    snap = cat.cells[0][0][0].id("incident_snapshots")
    with pytest.raises(asyncpg.RaiseError):
        await su.execute("UPDATE incident_snapshots SET data='{}' WHERE id=$1", snap)
    await su.execute("UPDATE incident_snapshots SET fresh_upload_received_at=now() WHERE id=$1", snap)


async def test_reporter_sees_policies_covering_own_plants(cat: Catalogue) -> None:
    mine, other = cat.cells[0][0]
    async with company(cat, mine, f"{{{mine.id('plants')}}}") as db:
        rows = await db.fetch("SELECT id FROM policies")
        assert {r["id"] for r in rows} == {mine.id("policies")} and other.id("policies")


def _doc(cat: Catalogue, cell: Cell, **change: object) -> Row:
    return {**cat.row("documents", cell), **change}


async def test_document_key_and_scan_status(cat: Catalogue) -> None:
    me, sibling = cat.cells[0][0][0], cat.cells[0][1][0]
    clean = {"scan_status": "clean", "sha256": b"h"}
    async with company(cat, me) as db:
        for key in (sibling.key("quarantine/"), sibling.key(), "shared/templates/x"):
            with pytest.raises(asyncpg.CheckViolationError):
                async with db.transaction():
                    await insert(db, "documents", _doc(cat, me, s3_key=key))
        with pytest.raises(DENIED):
            async with db.transaction():
                await insert(db, "documents", _doc(cat, me, s3_key=me.key(), **clean))
        await insert(db, "documents", _doc(cat, me, s3_key=me.key(), source="generated", **clean))
        for change in ("scan_status='clean', sha256='h'", "source='generated'"):
            with pytest.raises(DENIED):
                async with db.transaction():
                    await db.execute(f"UPDATE documents SET {change} WHERE id=$1", me.id("documents"))
        await db.execute("UPDATE documents SET expiry_date='2027-01-01' WHERE id=$1", me.id("documents"))


async def test_worker_sets_scan_result_and_clean_file_is_fixed(su: asyncpg.Connection, fresh: Cell) -> None:
    conn = await asyncpg.connect(dsn("app_worker"))
    async with conn.transaction():
        for k, v in (("tier", "company"), ("group_id", fresh.group), ("company_id", fresh.company)):
            await conn.execute("SELECT set_config($1,$2,true)", f"app.{k}", str(v))
        await conn.execute("SELECT set_config('app.plant_ids','*',true)")
        sql = "UPDATE documents SET scan_status='clean', sha256='h', s3_key=$2 WHERE id=$1"
        with pytest.raises(asyncpg.CheckViolationError):  # still in quarantine
            async with conn.transaction():
                await conn.execute(sql, fresh.id("documents"), fresh.key("quarantine/"))
        assert await conn.execute(sql, fresh.id("documents"), fresh.key()) == "UPDATE 1"
    await conn.close()
    async with as_tier("company", fresh.group, fresh.company) as db:
        with pytest.raises(DENIED):
            await db.execute("UPDATE documents SET s3_key=$2 WHERE id=$1", fresh.id("documents"), fresh.key())


async def test_document_owner_must_be_in_the_company(cat: Catalogue) -> None:
    me, sibling = cat.cells[0][0][0], cat.cells[0][1][0]
    owners = (
        ("incident", sibling.id("incidents")),
        ("claim", sibling.id("claims")),
        ("policy", sibling.id("policies")),
        ("sync_run", sibling.id("sync_runs")),
        ("company", sibling.company),
        ("template", uuid4()),
    )
    async with group(cat, 0) as db:  # the group can see both companies
        for owner, owner_id in owners:
            with pytest.raises(DENIED):
                async with db.transaction():
                    await insert(db, "documents", _doc(cat, me, owner_type=owner, owner_id=owner_id))


async def test_logo_and_receipt_stay_in_the_company(cat: Catalogue) -> None:
    me, sibling = cat.cells[0][0][0], cat.cells[0][1][0]
    async with group(cat, 0) as db:
        for sql, target in (
            ("UPDATE companies SET logo_document_id=$2 WHERE id=$1", me.company),
            (
                "UPDATE premium_instalments SET receipt_document_id=$2 WHERE id=$1",
                me.id("premium_instalments"),
            ),
            ("UPDATE sync_runs SET file_document_id=$2 WHERE id=$1", me.id("sync_runs")),
        ):
            assert await db.execute(sql, target, me.id("documents")) == "UPDATE 1"
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                async with db.transaction():
                    await db.execute(sql, target, sibling.id("documents"))


async def test_submitter_is_never_exposed(su: asyncpg.Connection, cat: Catalogue) -> None:
    me, sibling, stranger = cat.cells[0][0][0], cat.cells[0][1][0], cat.cells[1][0][0]
    doc, submission = me.id("documents:template"), me.id("template_submissions")
    read = "SELECT count(*) FROM template_submissions WHERE id=$1"
    read_doc = "SELECT count(*) FROM documents WHERE id=$1"
    for session, want in (
        (company(cat, me), 1),
        (platform(cat), 1),
        (company(cat, sibling), 0),
        (company(cat, stranger), 0),
        (group(cat, 0), 0),
        (group(cat, 1), 0),
    ):
        async with session as db:
            assert await db.fetchval(read, submission) == want
            assert await db.fetchval(read_doc, doc) == want
    columns = cat.columns["template_versions"] | cat.columns["templates"]
    assert not {c for c in columns if "company" in c or "group" in c or "submi" in c or "document" in c}
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute(
            "UPDATE template_versions SET s3_key=$2 WHERE id=$1", cat.lib["template_versions"], me.key()
        )


async def test_company_cannot_approve_its_template(cat: Catalogue) -> None:
    me = cat.cells[0][0][0]
    approve = (
        "UPDATE template_submissions SET status='approved', reviewed_by=app_user_id(), reviewed_at=now(),"
        " published_version_id=$2 WHERE id=$1"
    )
    async with company(cat, me) as db:
        with pytest.raises(DENIED):
            await db.execute(approve, me.id("template_submissions"), cat.lib["template_versions"])
    async with platform(cat) as db:
        done = await db.execute(approve, me.id("template_submissions"), cat.lib["template_versions"])
        assert done == "UPDATE 1"


async def test_unapproved_versions_are_for_the_platform(su: asyncpg.Connection, cat: Catalogue) -> None:
    vid = await su.fetchval(
        "INSERT INTO template_versions(template_id,version_no,s3_key,file_name,mime,size_bytes)"
        " VALUES($1,9999,$2,'template-v9999.pdf','m',1) RETURNING id",
        cat.lib["templates"],
        f"shared/templates/{uuid4()}",
    )
    sql = "SELECT count(*) FROM template_versions WHERE id=$1"
    async with company(cat, cat.cells[0][0][0]) as db:
        assert await db.fetchval(sql, vid) == 0
    async with platform(cat) as db:
        assert await db.fetchval(sql, vid) == 1


@pytest.mark.parametrize(
    "change",
    [
        "recipient_email_enc='other'",
        "expires_at=expires_at+interval '1 hour'",
        "otp_attempts=0",
        "revoked_at=NULL",
        "purpose='surveyor_upload'",
    ],
)
async def test_secure_link_cannot_be_reset(su: asyncpg.Connection, fresh: Cell, change: str) -> None:
    link = fresh.id("secure_links")
    await su.execute("UPDATE secure_links SET otp_attempts=5, revoked_at=now() WHERE id=$1", link)
    with pytest.raises(asyncpg.RaiseError):
        await su.execute(f"UPDATE secure_links SET {change} WHERE id=$1", link)
    with pytest.raises(asyncpg.CheckViolationError):
        await su.execute("UPDATE secure_links SET otp_attempts=6 WHERE id=$1", link)


async def test_public_lookups(su: asyncpg.Connection, fresh: Cell) -> None:
    token = await su.fetchval("SELECT email_token FROM claims WHERE id=$1", fresh.id("claims"))
    link = await su.fetchval("SELECT token_hash FROM secure_links WHERE id=$1", fresh.id("secure_links"))
    assert len(f"clm-{token}") <= 64 and len(token) == 40
    by_mail = "SELECT * FROM fn_claim_by_email_token($1)"
    worker, user = await asyncpg.connect(dsn("app_worker")), await asyncpg.connect(dsn("app_user"))
    row = await worker.fetchrow(by_mail, token)
    assert tuple(row) == (fresh.id("claims"), fresh.group, fresh.company, fresh.id("plants"))
    assert await worker.fetch(by_mail, "unknown") == []
    with pytest.raises(DENIED):
        await user.fetch(by_mail, token)
    row = await user.fetchrow("SELECT * FROM fn_link_lookup($1)", link)
    assert (row["link_id"], row["company_id"]) == (fresh.id("secure_links"), fresh.company)
    await worker.close()
    await user.close()


def own_row(cell: Cell) -> Row:
    return {"record_type": "users", "record_id": cell.id("users")}


async def test_consent_needs_a_published_notice_and_the_right_person(
    su: asyncpg.Connection, cat: Catalogue
) -> None:
    me, sibling = cat.cells[0][0][0], cat.cells[0][1][0]

    def record(**change: object) -> Row:
        return {**cat.row("consent_records", me), "given_by": me.id("users"), **change}

    async with company(cat, me) as db:
        with pytest.raises(asyncpg.CheckViolationError, match="not published"):
            async with db.transaction():
                await insert(db, "consent_records", record(purpose="run_insurance_claims"))
        with pytest.raises(DENIED):
            async with db.transaction():
                await insert(db, "consent_records", record(person_id=sibling.id("claim_contacts")))
        row = record(person_type="user", person_id=me.id("users"), **own_row(me))
        await insert(db, "consent_records", row)
        withdraw = "UPDATE consent_records SET withdrawn_at=now(), withdrawn_by=app_user_id() WHERE id=$1"
        with pytest.raises(asyncpg.RaiseError):
            async with db.transaction():
                await db.execute("UPDATE consent_records SET notice_version=2 WHERE id=$1", row["id"])
        assert await db.execute(withdraw, row["id"]) == "UPDATE 1"
        with pytest.raises(asyncpg.RaiseError):
            await db.execute(withdraw, row["id"])
    with pytest.raises(asyncpg.RaiseError):
        await su.execute("UPDATE consent_notices SET text='y' WHERE purpose='rls_test' AND version=1")


async def test_reporter_records_own_consent_only(cat: Catalogue) -> None:
    me = cat.cells[0][0][0]
    base = {**cat.row("consent_records", me), "given_by": me.id("users")}
    async with company(cat, me, f"{{{me.id('plants')}}}") as db:
        with pytest.raises(DENIED):
            async with db.transaction():
                await insert(db, "consent_records", base)
        await insert(
            db, "consent_records", {**base, "person_type": "user", "person_id": me.id("users"), **own_row(me)}
        )


async def test_group_admin_consent_is_private_to_the_group(su: asyncpg.Connection, cat: Catalogue) -> None:
    me, admin = cat.cells[0][0][0], cat.group_admins[0]
    row: Row = {
        **cat.row("consent_records", me),
        "tier": "group",
        "company_id": None,
        "person_type": "user",
        "person_id": admin,
        "record_type": "users",
        "record_id": admin,
        "given_by": admin,
    }
    await insert(su, "consent_records", row)
    sql = "SELECT count(*) FROM consent_records WHERE id=$1"
    for session, want in ((group(cat, 0), 1), (platform(cat), 1), (group(cat, 1), 0), (company(cat, me), 0)):
        async with session as db:
            assert await db.fetchval(sql, row["id"]) == want


async def test_closing_rules(su: asyncpg.Connection, fresh: Cell) -> None:
    ids: tuple[tuple[str, UUID], ...] = (
        ("UPDATE claims SET stage='closed' WHERE id=$1", fresh.id("claims")),
        ("UPDATE claims SET close_outcome='settled' WHERE id=$1", fresh.id("claims")),
        ("UPDATE incidents SET status='closed_no_claim' WHERE id=$1", fresh.id("incidents")),
        ("UPDATE queries SET status='closed' WHERE id=$1", fresh.id("queries")),
    )
    for sql, uid in ids:
        with pytest.raises(asyncpg.CheckViolationError):
            await su.execute(sql, uid)


async def test_link_and_grant_length(su: asyncpg.Connection, cat: Catalogue) -> None:
    late = datetime.now(UTC) + timedelta(days=8)
    with pytest.raises(asyncpg.CheckViolationError):
        await insert(su, "secure_links", {**cat.row("secure_links", cat.cells[0][0][0]), "expires_at": late})
