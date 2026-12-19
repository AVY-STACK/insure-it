"""STAGE-10: template library. Storage and the job queue are in-memory fakes with the real signatures."""

import hashlib
import io
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from app.core.context import TenantContext
from app.core.db import tenant_session
from app.core.keys import clear_cache
from app.core.queue import Message
from app.core.ratelimit import InMemoryRateLimitStore, RateLimiter
from app.jobs.worker import Services
from app.main import create_app
from app.modules.templates.extract import scan_file
from app.modules.templates.jobs import notify_template_approved
from app.modules.templates.router import router as templates_router
from tests.modules.conftest import ORIGIN, Org, Person, Seeder

API = "/api/v1"

SHIM = """
GRANT SELECT (group_id, company_id, policy_type_id, insurer_id, status, deleted_at) ON policies TO app_definer;
DROP POLICY IF EXISTS p_definer ON policies;
CREATE POLICY p_definer ON policies FOR SELECT TO app_definer USING (true);
CREATE OR REPLACE FUNCTION fn_companies_using_template(p_type uuid, p_insurer uuid)
RETURNS TABLE (group_id uuid, company_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS
$$ SELECT DISTINCT p.group_id, p.company_id FROM public.policies p
   WHERE p.policy_type_id = p_type AND (p_insurer IS NULL OR p.insurer_id = p_insurer)
     AND p.deleted_at IS NULL AND p.status <> 'cancelled' $$;
ALTER FUNCTION fn_companies_using_template(uuid, uuid) OWNER TO app_definer;
REVOKE ALL ON FUNCTION fn_companies_using_template(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_companies_using_template(uuid, uuid) TO app_worker;
"""
UNSHIM = """
REVOKE EXECUTE ON FUNCTION fn_companies_using_template(uuid, uuid) FROM app_worker;
DROP FUNCTION IF EXISTS fn_companies_using_template(uuid, uuid);
DROP POLICY IF EXISTS p_definer ON policies;
REVOKE SELECT (group_id, company_id, policy_type_id, insurer_id, status, deleted_at) ON policies FROM app_definer;
"""


@pytest.fixture(scope="module", autouse=True)
async def scope_function() -> AsyncIterator[None]:
    """TEMPORARY until the migration adds fn_companies_using_template (the SQL goes to the migration owner)."""
    conn = await asyncpg.connect(dsn_su())
    await conn.execute(SHIM)
    yield
    await conn.execute(UNSHIM)
    await conn.close()


def dsn_su() -> str:
    from tests.conftest import dsn

    return dsn("postgres")


@dataclass
class FakeBlob:
    objects: dict[str, bytes] = field(default_factory=dict)
    copies: list[tuple[str, str]] = field(default_factory=list)

    async def read(self, key: str, version_id: str | None, limit: int = 0) -> bytes:
        return self.objects[key]

    async def copy(self, src_key: str, src_version: str | None, dst_key: str) -> None:
        self.objects[dst_key] = self.objects[src_key]
        self.copies.append((src_key, dst_key))

    async def presign_get(
        self, key: str, *, file_name: str, content_type: str, version_id: str | None = None, expires: int
    ) -> str:
        return f"https://files.test/{key}?name={file_name}&expires={expires}"


@dataclass
class FakeJobs:
    sent: list[tuple[str, UUID]] = field(default_factory=list)

    async def send(self, job: str, record_id: UUID, request_id: UUID | None = None) -> None:
        self.sent.append((job, record_id))


@pytest.fixture
async def seed(su: asyncpg.Connection) -> Seeder:
    clear_cache()
    return Seeder(su)


@pytest.fixture
def blob() -> FakeBlob:
    return FakeBlob()


@pytest.fixture
def jobs() -> FakeJobs:
    return FakeJobs()


@pytest.fixture
async def client(blob: FakeBlob, jobs: FakeJobs) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.state.limiter = RateLimiter(InMemoryRateLimitStore())
    app.state.storage = blob
    app.state.queue = jobs
    app.include_router(templates_router, prefix=API)
    ip = f"10.9.{uuid4().int % 250}.{uuid4().int % 250}"
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False, client=(ip, 5000))
    async with httpx.AsyncClient(
        transport=transport, base_url="https://api.test", headers={"Origin": ORIGIN}
    ) as c:
        yield c


@dataclass
class World:
    c1a: Org
    c1b: Org
    c2a: Org
    a1: Person
    b1: Person
    a2: Person
    platform: Person
    insurer_a: UUID
    insurer_b: UUID
    fire: UUID
    template: UUID


@pytest.fixture
async def world(seed: Seeder, su: asyncpg.Connection) -> World:
    c1a, c1b, c2a = await seed.org(), await seed.org(), await seed.org()
    platform = await seed.user("platform")
    ins_a = await su.fetchval(
        "INSERT INTO insurers(name) VALUES($1) RETURNING id", f"Insurer A {uuid4().hex[:6]}"
    )
    ins_b = await su.fetchval(
        "INSERT INTO insurers(name) VALUES($1) RETURNING id", f"Insurer B {uuid4().hex[:6]}"
    )
    fire = await su.fetchval("SELECT id FROM policy_types WHERE code='FIRE'")
    item = await su.fetchval(
        "INSERT INTO checklist_items(policy_type_id,insurer_id,document_name,claim_stage)"
        " VALUES($1,$2,'Claim form','documents') RETURNING id",
        fire, ins_a,
    )  # fmt: skip
    template = await su.fetchval(
        "INSERT INTO templates(checklist_item_id,insurer_id) VALUES($1,$2) RETURNING id", item, ins_a
    )
    for org, insurer in ((c1b, ins_a), (c2a, ins_b)):  # C1B insures with insurer A, C2A with insurer B
        await policy(su, org, insurer, fire)
    return World(
        c1a, c1b, c2a, await seed.user("company", c1a), await seed.user("company", c1b),
        await seed.user("company", c2a), platform, ins_a, ins_b, fire, template,
    )  # fmt: skip


async def policy(su: asyncpg.Connection, org: Org, insurer: UUID, type_id: UUID) -> UUID:
    group = await su.fetchval("SELECT group_id FROM companies WHERE id=$1", org.company)
    pid: UUID = await su.fetchval(
        "INSERT INTO policies(group_id,company_id,policy_no,policy_type_id,insurer_id,period_from,period_to,"
        "sum_insured,status) VALUES($1,$2,$3,$4,$5,$6,$7,1000000,'active') RETURNING id",
        group, org.company, f"P-{uuid4().hex[:8]}", type_id, insurer,
        date.today() - timedelta(days=30), date.today() + timedelta(days=300),
    )  # fmt: skip
    return pid


async def add_version(su: asyncpg.Connection, w: World, blob: FakeBlob, n: int = 1) -> UUID:
    key = f"shared/templates/{uuid4().hex}/template-v{n}.pdf"
    blob.objects[key] = PDF_BLANK
    vid: UUID = await su.fetchval(
        "INSERT INTO template_versions(template_id,version_no,s3_key,file_name,mime,size_bytes,sha256,scan_status,"
        "status,reviewed_by,reviewed_at) VALUES($1,$2,$3,$4,'application/pdf',100,$5,'clean','approved',$6,now())"
        " RETURNING id",
        w.template, n, key, f"template-v{n}.pdf", hashlib.sha256(b"x").digest(), w.platform.id,
    )  # fmt: skip
    await su.execute("UPDATE templates SET current_version_id=$1 WHERE id=$2", vid, w.template)
    return vid


def pdf(text: str | None) -> bytes:
    """A tiny valid PDF; `text` is drawn on the page."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode() if text else b""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


PDF_BLANK = pdf(None)


def docx(text: str, *, author: str | None = None) -> bytes:
    body = f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        z.writestr("word/document.xml", body)
        if author:
            z.writestr(
                "docProps/core.xml",
                f"<cp:coreProperties xmlns:cp='x' xmlns:dc='y'><dc:creator>{author}</dc:creator></cp:coreProperties>",
            )
    return out.getvalue()


async def upload_doc(
    su: asyncpg.Connection, blob: FakeBlob, org: Org, name: str, data: bytes, scan: str = "clean"
) -> UUID:
    ident = uuid4()
    key = f"g/{org.group}/c/{org.company}/company/{ident}"
    blob.objects[key] = data
    await su.execute(
        "INSERT INTO documents(id,group_id,company_id,owner_type,owner_id,file_name,s3_key,mime,size_bytes,sha256,"
        "scan_status) VALUES($1,$2,$3,'company',$3,$4,$5,'application/octet-stream',$6,$7,$8)",
        ident, org.group, org.company, name, key, max(len(data), 1), hashlib.sha256(data).digest(), scan,
    )  # fmt: skip
    return ident


async def submit(client: httpx.AsyncClient, w: World, person: Person, doc: UUID) -> httpx.Response:
    return await client.post(
        f"{API}/templates/{w.template}/submissions", json={"document_id": str(doc)}, headers=person.headers()
    )


async def queue_item(client: httpx.AsyncClient, w: World, sid: str) -> dict[str, object]:
    items = (await client.get(f"{API}/platform/template-queue", headers=w.platform.headers())).json()["items"]
    return next(q for q in items if q["id"] == sid)  # type: ignore[no-any-return]


async def approve(client: httpx.AsyncClient, w: World, sid: str, ack: bool = False) -> httpx.Response:
    return await client.post(
        f"{API}/platform/template-submissions/{sid}/approve",
        json={"acknowledge_manual_check": ack}, headers=w.platform.headers(),
    )  # fmt: skip


# ---- company view and submissions ---------------------------------------------------------------------


async def test_company_view_filters_by_insurer_and_policy_type(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, world: World
) -> None:
    await add_version(su, world, blob)
    h = world.a2.headers()
    everything = (await client.get(f"{API}/templates", headers=h)).json()["items"]
    mine = [t for t in everything if t["id"] == str(world.template)]
    assert mine and mine[0]["file_name"] == "template-v1.pdf" and mine[0]["version_no"] == 1
    by_a = await client.get(f"{API}/templates", params={"insurer_id": str(world.insurer_a)}, headers=h)
    assert str(world.template) in {t["id"] for t in by_a.json()["items"]}
    by_b = await client.get(f"{API}/templates", params={"insurer_id": str(world.insurer_b)}, headers=h)
    assert str(world.template) not in {t["id"] for t in by_b.json()["items"]}
    other = await client.get(f"{API}/templates", params={"policy_type_id": str(uuid4())}, headers=h)
    assert other.json()["items"] == []
    dl = await client.get(f"{API}/templates/{world.template}/download", headers=h)
    assert dl.status_code == 200 and "template-v1.pdf" in dl.json()["url"]


async def test_submission_is_pending_and_private_while_current_version_still_downloads(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, world: World
) -> None:
    await add_version(su, world, blob)
    doc = await upload_doc(su, blob, world.c1a, "my claim form v2.pdf", pdf("v2"))
    r = await submit(client, world, world.a1, doc)
    assert r.status_code == 201 and r.json()["status"] == "pending"
    mine = (await client.get(f"{API}/templates/submissions", headers=world.a1.headers())).json()["items"]
    assert [s["status"] for s in mine] == ["pending"]
    assert (await client.get(f"{API}/templates/submissions", headers=world.b1.headers())).json()[
        "items"
    ] == []
    queue = (await client.get(f"{API}/platform/template-queue", headers=world.platform.headers())).json()[
        "items"
    ]
    assert str(r.json()["id"]) in {q["id"] for q in queue}
    assert (
        await client.get(f"{API}/templates/{world.template}/download", headers=world.b1.headers())
    ).status_code == 200
    again = await submit(
        client, world, world.a1, await upload_doc(su, blob, world.c1a, "x.pdf", pdf("again"))
    )
    assert again.status_code == 409 and again.json()["code"] == "already_pending"


async def test_submit_refuses_other_companies_files_and_wrong_types(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, world: World
) -> None:
    theirs = await upload_doc(su, blob, world.c1b, "form.pdf", pdf("x"))
    assert (await submit(client, world, world.a1, theirs)).status_code == 404
    csv_doc = await upload_doc(su, blob, world.c1a, "data.csv", b"a,b\n")
    bad = await submit(client, world, world.a1, csv_doc)
    assert (bad.status_code, bad.json()["code"]) == (422, "type_not_allowed")
    viewer = await Seeder(su).user("company", world.c1a, admin=False, permissions=("policies.view",))
    ok_doc = await upload_doc(su, blob, world.c1a, "form.pdf", pdf("x"))
    assert (await submit(client, world, viewer, ok_doc)).status_code == 403


# ---- platform review ---------------------------------------------------------------------------------


async def test_approve_makes_new_version_current_archives_old_and_queues_the_notice_job(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, jobs: FakeJobs, world: World
) -> None:
    v1 = await add_version(su, world, blob)
    sid = (
        await submit(
            client, world, world.a1, await upload_doc(su, blob, world.c1a, "Tata form.pdf", pdf("v2"))
        )
    ).json()["id"]
    r = await approve(client, world, sid)
    assert r.status_code == 200 and r.json() == {"id": sid, "status": "approved", "version_no": 2}
    versions = {
        x["version_no"]: x
        for x in await su.fetch("SELECT * FROM template_versions WHERE template_id=$1", world.template)
    }
    assert (versions[1]["status"], versions[2]["status"]) == ("archived", "approved")
    assert (
        await su.fetchval("SELECT current_version_id FROM templates WHERE id=$1", world.template)
        == versions[2]["id"]
    )
    assert versions[2]["file_name"] == "template-v2.pdf" and versions[2]["s3_key"].startswith(
        "shared/templates/"
    )
    assert versions[1]["id"] == v1
    assert jobs.sent == [("notify_template_approved", versions[2]["id"])]
    for person in (world.b1, world.a2):
        dl = (await client.get(f"{API}/templates/{world.template}/download", headers=person.headers())).json()
        assert "template-v2.pdf" in dl["url"]
    own = (await client.get(f"{API}/templates/submissions", headers=world.a1.headers())).json()["items"]
    assert own[0]["status"] == "approved"
    again = await approve(client, world, sid)
    assert again.status_code == 409 and again.json()["code"] == "already_reviewed"


async def test_reject_keeps_current_version_and_shows_the_note_to_the_submitter(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, jobs: FakeJobs, world: World
) -> None:
    await add_version(su, world, blob)
    sid = (
        await submit(client, world, world.a1, await upload_doc(su, blob, world.c1a, "f.pdf", pdf("v2")))
    ).json()["id"]
    r = await client.post(
        f"{API}/platform/template-submissions/{sid}/reject",
        json={"note": "Wrong insurer logo"},
        headers=world.platform.headers(),
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    own = (await client.get(f"{API}/templates/submissions", headers=world.a1.headers())).json()["items"][0]
    assert (own["status"], own["review_note"]) == ("rejected", "Wrong insurer logo")
    current = [
        t
        for t in (await client.get(f"{API}/templates", headers=world.a1.headers())).json()["items"]
        if t["id"] == str(world.template)
    ]
    assert current[0]["version_no"] == 1 and jobs.sent == []
    empty = await client.post(
        f"{API}/platform/template-submissions/{uuid4()}/reject",
        json={"note": ""},
        headers=world.platform.headers(),
    )
    assert empty.status_code == 422


async def test_company_and_group_admins_cannot_review(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, seed: Seeder, world: World
) -> None:
    sid = (
        await submit(client, world, world.a1, await upload_doc(su, blob, world.c1a, "f.pdf", pdf("v")))
    ).json()["id"]
    group_admin = await seed.user("group", world.c1a)
    for person in (world.a1, world.b1, group_admin):
        for action, payload in (("approve", {}), ("reject", {"note": "no"})):
            r = await client.post(
                f"{API}/platform/template-submissions/{sid}/{action}", json=payload, headers=person.headers()
            )
            assert r.status_code == 403
        assert (
            await client.get(f"{API}/platform/template-queue", headers=person.headers())
        ).status_code == 403
    assert await su.fetchval("SELECT status FROM template_submissions WHERE id=$1", UUID(sid)) == "pending"


async def test_database_refuses_review_by_company_sessions(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, world: World
) -> None:
    sid = (
        await submit(client, world, world.a1, await upload_doc(su, blob, world.c1a, "f.pdf", pdf("v")))
    ).json()["id"]
    for who, org in ((world.a1, world.c1a), (world.b1, world.c1b)):
        ctx = TenantContext(who.id, "company", org.group, org.company, is_admin=True)
        async with tenant_session(ctx) as s:
            from sqlalchemy import text

            seen = (
                await s.execute(
                    text("SELECT count(*) FROM template_submissions WHERE id=:i"), {"i": UUID(sid)}
                )
            ).scalar_one()
            assert seen == (1 if who is world.a1 else 0)  # another company's pending version returns no rows
            try:
                done = await s.execute(
                    text("UPDATE template_submissions SET status='approved' WHERE id=:i"), {"i": UUID(sid)}
                )
                assert done.rowcount == 0
            except Exception:  # a check or policy may refuse outright; either way nothing changes
                pass
    assert await su.fetchval("SELECT status FROM template_submissions WHERE id=$1", UUID(sid)) == "pending"


# ---- automated checks ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text_in", "finding"),
    [
        ("Write to claims@example.com", "email"),
        ("Call 98765 43210 now", "phone"),
        ("Insured PAN ABCDE1234F here", "pan"),
        ("GSTIN 27ABCDE1234F1Z5 here", "gstin"),
    ],
)
async def test_docx_with_personal_data_needs_manual_check(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    blob: FakeBlob,
    world: World,
    text_in: str,
    finding: str,
) -> None:
    sid = (
        await submit(client, world, world.a1, await upload_doc(su, blob, world.c1a, "f.docx", docx(text_in)))
    ).json()["id"]
    item = await queue_item(client, world, sid)
    assert item["checks"]["findings"] == [finding] and item["checks"]["needs_manual_check"] is True
    assert item["checks"]["approvable"] is True
    blocked = await approve(client, world, item["id"])
    assert (blocked.status_code, blocked.json()["code"]) == (409, "manual_check_required")
    assert (await approve(client, world, item["id"], ack=True)).status_code == 200


async def test_blank_docx_and_pdf_show_no_flag_and_author_metadata_is_flagged(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, world: World
) -> None:
    await submit(
        client,
        world,
        world.a1,
        await upload_doc(su, blob, world.c1a, "blank.docx", docx("Policy No: ______")),
    )
    item = (await client.get(f"{API}/platform/template-queue", headers=world.platform.headers())).json()[
        "items"
    ][0]
    assert item["checks"]["findings"] == [] and item["checks"]["needs_manual_check"] is False
    assert (await approve(client, world, item["id"])).status_code == 200
    assert scan_file("pdf", pdf("Name: ______")).kinds == []
    assert scan_file("pdf", pdf("mail me: a.b@corp.example")).kinds == ["email"]
    assert scan_file("docx", docx("Form", author="Rahul Sharma")).kinds == ["author_metadata"]


async def test_infected_or_wrong_type_is_never_approvable(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, world: World
) -> None:
    infected = await upload_doc(su, blob, world.c1a, "f.pdf", pdf("v"), scan="infected")
    sid = (await submit(client, world, world.a1, infected)).json()["id"]
    item = await queue_item(client, world, sid)
    assert item["checks"]["approvable"] is False and item["checks"]["scan_status"] == "infected"
    blocked = await approve(client, world, sid, ack=True)
    assert (blocked.status_code, blocked.json()["code"]) == (409, "not_approvable")
    await su.execute(
        "UPDATE template_submissions SET status='rejected', review_note='x', reviewed_by=$2, reviewed_at=now() WHERE id=$1",
        UUID(sid),
        world.platform.id,
    )
    liar = await upload_doc(su, blob, world.c1a, "fake.pdf", b"MZ not a pdf at all")
    sid2 = (await submit(client, world, world.a1, liar)).json()["id"]
    item2 = next(
        q
        for q in (
            await client.get(f"{API}/platform/template-queue", headers=world.platform.headers())
        ).json()["items"]
        if q["id"] == sid2
    )
    assert item2["checks"]["type_ok"] is False and item2["checks"]["approvable"] is False
    assert (await approve(client, world, sid2, ack=True)).status_code == 409


async def test_scanner_child_failure_means_manual_check_not_a_crash() -> None:
    assert scan_file("pdf", b"%PDF-1.4 garbage").scanned is False
    assert scan_file("docx", b"not a zip").kinds == ["unscannable"]
    assert scan_file("pdf", pdf("x"), memory=20 * 2**20).scanned is False


# ---- notices (C-16) and anonymity (C-09) ---------------------------------------------------------------


async def test_notice_job_reaches_only_companies_with_that_insurer_and_type_and_is_idempotent(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, jobs: FakeJobs, world: World
) -> None:
    sid = (
        await submit(client, world, world.a1, await upload_doc(su, blob, world.c1a, "f.pdf", pdf("v2")))
    ).json()["id"]
    await approve(client, world, sid)
    vid = jobs.sent[0][1]
    msg = Message("r", "notify_template_approved", vid, None, 1)
    for _ in range(2):  # a duplicate delivery changes nothing
        await notify_template_approved(msg, Services(None, None, None))  # type: ignore[arg-type]

    def count(org: Org) -> object:
        return su.fetchval(
            "SELECT count(*) FROM notifications n JOIN users u ON u.id=n.user_id WHERE u.company_id=$1 AND n.type='template_approved'",
            org.company,
        )

    assert await count(world.c1b) == 1
    assert await count(world.c2a) == 0
    assert await count(world.c1a) == 0  # the submitter's company has no policy with that insurer here
    note = await su.fetchrow("SELECT title, body, link FROM notifications WHERE type='template_approved'")
    assert note is not None and "Claim form" in note["body"]


async def test_nothing_a_company_sees_reveals_the_submitter(
    client: httpx.AsyncClient, su: asyncpg.Connection, blob: FakeBlob, jobs: FakeJobs, world: World
) -> None:
    await policy(su, world.c1a, world.insurer_a, world.fire)  # so the submitter's own company is notified too
    sid = (
        await submit(
            client, world, world.a1, await upload_doc(su, blob, world.c1a, "Secret Tata Form.pdf", pdf("v2"))
        )
    ).json()["id"]
    await approve(client, world, sid)
    await notify_template_approved(
        Message("r", "notify_template_approved", jobs.sent[0][1], None, 1), Services(None, None, None)
    )  # type: ignore[arg-type]
    names = [await su.fetchval("SELECT name FROM companies WHERE id=$1", world.c1a.company)]
    secrets = [
        str(world.c1a.company),
        str(world.c1a.group),
        world.c1a.alias,
        world.c1a.group_alias,
        str(world.a1.id),
        "Secret Tata",
        *names,
    ]
    seen: list[str] = []
    for viewer in (world.b1, world.a2):
        h = viewer.headers()
        seen += [
            (await client.get(f"{API}/templates", headers=h)).text,
            (await client.get(f"{API}/templates/{world.template}/download", headers=h)).text,
            (await client.get(f"{API}/templates/submissions", headers=h)).text,
            (await client.get(f"{API}/notifications", headers=h)).text,
            (await client.get(f"{API}/audit-log", headers=h)).text,
        ]
    row = await su.fetchrow(
        "SELECT * FROM template_versions WHERE template_id=$1 AND status='approved'", world.template
    )
    assert row is not None
    seen.append(str(dict(row)))
    assert not any(s in blob_text for s in secrets for blob_text in seen), "a company-only identifier leaked"
    assert row["s3_key"].startswith("shared/templates/") and row["file_name"] == "template-v1.pdf"
    queue = (await client.get(f"{API}/platform/template-queue", headers=world.platform.headers())).text
    assert str(world.c1a.company) not in queue and str(world.c1a.group) not in queue
