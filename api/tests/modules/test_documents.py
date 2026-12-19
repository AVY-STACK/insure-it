"""STAGE-7: uploads, scan worker, downloads. S3 and SQS are moto, clamd is the stand-in from tests/stack.

moto does not check signatures, so the signing tests assert the signed parameters, not a refusal."""

import asyncio
import hashlib
import io
import sys
import zipfile
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import asyncpg
import boto3  # type: ignore[import-untyped]
import httpx
import pytest
from moto.server import ThreadedMotoServer

from app.core.config import Settings
from app.core.queue import JobQueue, Message
from app.core.scanner import Clamd
from app.core.storage import Storage, attachment_disposition
from app.jobs import documents as _jobs  # noqa: F401  # registers scan_document
from app.jobs.worker import REGISTRY, Services, job, process, run_once
from tests.modules.conftest import Org, Person, Seeder
from tests.rls.catalogue import Cell, build

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests" / "stack"))
from fake_clamd import EICAR, FakeClamd  # type: ignore[import-not-found]

API = "/api/v1"
BUCKET = "insureit-files"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@pytest.fixture(scope="module")
def moto(monkeypatch_module: pytest.MonkeyPatch) -> Iterator[str]:
    server = ThreadedMotoServer("127.0.0.1", 0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    url = f"http://{host}:{port}"
    for k, v in (("AWS_ACCESS_KEY_ID", "testing"), ("AWS_SECRET_ACCESS_KEY", "testing")):
        monkeypatch_module.setenv(k, v)
    s3 = boto3.client("s3", endpoint_url=url, region_name="ap-south-1")
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
    s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
    yield url
    server.stop()


@pytest.fixture(scope="module")
def monkeypatch_module() -> Iterator[pytest.MonkeyPatch]:
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


@pytest.fixture(scope="module")
async def clamd_port() -> AsyncIterator[int]:
    fake = FakeClamd()
    await fake.start("127.0.0.1", 0)
    assert fake._server is not None
    yield int(fake._server.sockets[0].getsockname()[1])
    fake.stop()


@pytest.fixture
async def stack(moto: str, clamd_port: int) -> Services:
    sqs = boto3.client("sqs", endpoint_url=moto, region_name="ap-south-1")
    q = sqs.create_queue(QueueName=f"jobs-{uuid4().hex[:8]}")["QueueUrl"]
    s = Settings(
        env="test", s3_endpoint_url=moto, sqs_endpoint_url=moto, sqs_jobs_queue_url=q,
        clamav_host="127.0.0.1", clamav_port=clamd_port, s3_bucket_files=BUCKET,
    )  # fmt: skip
    return Services(Storage(s), Clamd(s), JobQueue(s))


@pytest.fixture
async def dclient(client: httpx.AsyncClient, stack: Services) -> httpx.AsyncClient:
    client.app.state.storage = stack.storage  # type: ignore[attr-defined]
    client.app.state.queue = stack.queue  # type: ignore[attr-defined]
    return client


@pytest.fixture
async def world(seed: Seeder) -> tuple[Org, Person, Person]:
    org = await seed.org()
    admin = await seed.user("company", org)
    await seed.user("company", org)
    return org, admin, await seed.user("company", org, admin=False, permissions=("policies.view",))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def request(
    owner: Org | UUID, data: bytes, name: str = "policy.pdf", mime: str = "application/pdf", **over: object
) -> dict[str, object]:
    owner_id = owner.company if isinstance(owner, Org) else owner
    return {
        "owner_type": "company", "owner_id": str(owner_id), "file_name": name, "mime": mime,
        "size_bytes": len(data), "sha256": sha(data), **over,
    }  # fmt: skip


async def put(url: str, headers: dict[str, str], data: bytes) -> None:
    async with httpx.AsyncClient() as c:
        r = await c.put(
            url,
            content=data,
            headers={
                k: v for k, v in headers.items() if k.lower() not in {"if-none-match", "content-length"}
            },
        )
        assert r.status_code == 200, r.text


async def upload(
    c: httpx.AsyncClient,
    svc: Services,
    who: Person,
    org: Org,
    data: bytes = PDF,
    *,
    scan: bool = True,
    **over: object,
) -> str:
    """Start, PUT, complete, and by default let the worker scan. Returns the document id."""
    body = request(org, data, **over)  # type: ignore[arg-type]
    r = await c.post(f"{API}/documents/uploads", json=body, headers=who.headers())
    assert r.status_code == 201, r.text
    await put(r.json()["upload"]["url"], r.json()["upload"]["headers"], data)
    doc = r.json()["document_id"]
    done = await c.post(f"{API}/documents/{doc}/complete", headers=who.headers())
    assert done.status_code == 200, done.text
    if scan:
        assert await run_once(svc) == 1
    return str(doc)


async def test_clean_upload_flow_end_to_end(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-07-01, 02, 07, 08, 17"""
    org, admin, _ = world
    r = await dclient.post(f"{API}/documents/uploads", json=request(org, PDF), headers=admin.headers())
    assert r.status_code == 201
    doc = r.json()["document_id"]
    await put(r.json()["upload"]["url"], r.json()["upload"]["headers"], PDF)
    pending = await dclient.post(f"{API}/documents/{doc}/complete", headers=admin.headers())
    assert pending.json()["scan_status"] == "pending"
    blocked = await dclient.post(f"{API}/documents/{doc}/download-url", headers=admin.headers())
    assert blocked.status_code == 409 and "url" not in blocked.text
    assert await run_once(stack) == 1
    row = await su.fetchrow("SELECT s3_key, scan_status, sha256 FROM documents WHERE id=$1", UUID(doc))
    assert (
        row is not None
        and row["scan_status"] == "clean"
        and bytes(row["sha256"]) == hashlib.sha256(PDF).digest()
    )
    assert row["s3_key"] == f"g/{org.group}/c/{org.company}/company/{row['s3_key'].rsplit('/', 1)[1]}"
    assert "policy" not in row["s3_key"].split("/c/")[1]  # no file name in the key
    assert await stack.storage.head("quarantine/" + row["s3_key"]) is None  # quarantine copy is gone
    dl = await dclient.post(f"{API}/documents/{doc}/download-url", headers=admin.headers())
    assert dl.status_code == 200 and dl.headers["cache-control"] == "no-store"
    q = parse_qs(urlparse(dl.json()["url"]).query)
    assert q["X-Amz-Expires"] == ["300"] and "attachment" in q["response-content-disposition"][0]
    async with httpx.AsyncClient() as c:
        got = await c.get(dl.json()["url"])
    assert got.status_code == 200 and got.content == PDF
    actions = [
        r["action"]
        for r in await su.fetch("SELECT action FROM audit_log WHERE entity_id=$1 ORDER BY at", UUID(doc))
    ]
    assert actions == [
        "documents.upload_url",
        "documents.upload_complete",
        "job.documents.clean",
        "documents.download_url",
    ]


async def test_the_signed_put_binds_size_type_checksum_and_expiry(
    dclient: httpx.AsyncClient, world: tuple[Org, Person, Person]
) -> None:
    """F-1. moto does not check signatures: this asserts what is signed, not that S3 refuses."""
    org, admin, _ = world
    r = await dclient.post(f"{API}/documents/uploads", json=request(org, PDF), headers=admin.headers())
    up = r.json()["upload"]
    q = parse_qs(urlparse(up["url"]).query)
    signed = set(q["X-Amz-SignedHeaders"][0].split(";"))
    assert q["X-Amz-Expires"] == ["300"] and up["expires_in"] == 300
    assert {"content-type", "content-length", "x-amz-checksum-sha256", "if-none-match"} <= signed, signed
    assert up["headers"]["Content-Length"] == str(len(PDF))
    assert up["headers"]["x-amz-checksum-sha256"] != sha(PDF)  # base64 of the digest, as S3 expects
    assert "g/" in urlparse(up["url"]).path and "quarantine/" in urlparse(up["url"]).path


@pytest.mark.parametrize(
    ("name", "mime", "code"),
    [
        ("macro.xlsm", "application/vnd.ms-excel.sheet.macroEnabled.12", "type_not_allowed"),
        ("run.exe", "application/octet-stream", "type_not_allowed"),
        ("logo.svg", "image/svg+xml", "type_not_allowed"),
        ("all.zip", "application/zip", "type_not_allowed"),
        ("noext", "application/pdf", "type_not_allowed"),
        ("a.pdf", "text/html", "mime_mismatch"),
    ],
)
async def test_type_allow_list(
    dclient: httpx.AsyncClient, world: tuple[Org, Person, Person], name: str, mime: str, code: str
) -> None:
    """AC-07-05"""
    org, admin, _ = world
    r = await dclient.post(
        f"{API}/documents/uploads", json=request(org, PDF, name, mime), headers=admin.headers()
    )
    assert (r.status_code, r.json()["code"]) == (422, code)


@pytest.mark.parametrize(
    ("name", "mime"),
    [
        ("a.pdf", "application/pdf"),
        ("a.png", "image/png"),
        ("a.jpg", "image/jpeg"),
        ("a.heic", "image/heic"),
        ("a.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("a.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("a.csv", "text/csv"),
        ("a.eml", "message/rfc822"),
        ("a.msg", "application/vnd.ms-outlook"),
    ],
)
async def test_every_accepted_type_starts(
    dclient: httpx.AsyncClient, world: tuple[Org, Person, Person], name: str, mime: str
) -> None:
    org, admin, _ = world
    r = await dclient.post(
        f"{API}/documents/uploads", json=request(org, PDF, name, mime), headers=admin.headers()
    )
    assert r.status_code == 201, r.text


async def test_size_limits(dclient: httpx.AsyncClient, world: tuple[Org, Person, Person]) -> None:
    """AC-07-06"""
    org, admin, _ = world
    mb = 1024 * 1024
    for name, mime, size, status in (
        ("a.pdf", "application/pdf", 25 * mb, 201), ("a.pdf", "application/pdf", 25 * mb + 1, 422),
        ("a.jpg", "image/jpeg", 10 * mb, 201), ("a.jpg", "image/jpeg", 10 * mb + 1, 422),
    ):  # fmt: skip
        body = {**request(org, PDF, name, mime), "size_bytes": size}
        r = await dclient.post(f"{API}/documents/uploads", json=body, headers=admin.headers())
        assert r.status_code == status, (name, size, r.text)
    zero = {**request(org, PDF), "size_bytes": 0}
    assert (
        await dclient.post(f"{API}/documents/uploads", json=zero, headers=admin.headers())
    ).status_code == 422


async def test_extra_fields_and_foreign_owner_are_refused(
    dclient: httpx.AsyncClient, world: tuple[Org, Person, Person], seed: Seeder
) -> None:
    org, admin, _ = world
    other = await seed.org("other.example")
    h = admin.headers()
    assert (
        await dclient.post(
            f"{API}/documents/uploads",
            json={**request(org, PDF), "company_id": str(other.company)},
            headers=h,
        )
    ).status_code == 422
    assert (
        await dclient.post(f"{API}/documents/uploads", json=request(other, PDF), headers=h)
    ).status_code == 404
    bad = {**request(org, PDF), "owner_type": "policy", "owner_id": str(uuid4())}
    assert (await dclient.post(f"{API}/documents/uploads", json=bad, headers=h)).status_code == 404


async def test_eicar_is_marked_infected_and_leaves_no_versions(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-07-03, F-8"""
    org, admin, _ = world
    data = EICAR + b"\n"
    doc = await upload(dclient, stack, admin, org, data, name="eicar.csv", mime="text/csv")
    key = await su.fetchval("SELECT s3_key FROM documents WHERE id=$1", UUID(doc))
    assert await su.fetchval("SELECT scan_status FROM documents WHERE id=$1", UUID(doc)) == "infected"
    s3 = boto3.client("s3", endpoint_url=stack.storage._s.s3_endpoint_url, region_name="ap-south-1")
    listed = s3.list_object_versions(Bucket=BUCKET, Prefix=key)
    assert not listed.get("Versions") and not listed.get("DeleteMarkers")
    r = await dclient.post(f"{API}/documents/{doc}/download-url", headers=admin.headers())
    assert r.status_code == 410 and "url" not in r.text
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action='job.documents.infected' AND entity_id=$1", UUID(doc)
        )
        == 1
    )


async def test_disguised_files_are_rejected_by_content(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-07-04, F-3"""
    org, admin, _ = world
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w/>")
        z.writestr("word/vbaProject.bin", b"x")
    samples = {
        "invoice.pdf": b"MZ\x90\x00 this is a Windows program",
        "photo.png": b"\xff\xd8\xff jpeg named png",
        "macro.docx": buf.getvalue(),
        "js.pdf": PDF + b"/JavaScript (app.alert(1))",
        "bin.csv": b"a,b\n\x00\x01",
    }
    mimes = {"pdf": "application/pdf", "png": "image/png", "csv": "text/csv",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}  # fmt: skip
    for name, data in samples.items():
        doc = await upload(dclient, stack, admin, org, data, name=name, mime=mimes[name.rsplit(".", 1)[1]])
        row = await su.fetchrow("SELECT deleted_at, scan_status FROM documents WHERE id=$1", UUID(doc))
        assert row is not None and row["deleted_at"] is None and row["scan_status"] == "rejected", name
        shown = await dclient.get(f"{API}/documents/{doc}", headers=admin.headers())
        assert shown.json()["scan_status"] == "rejected"
        assert (
            await dclient.post(f"{API}/documents/{doc}/download-url", headers=admin.headers())
        ).status_code == 410
        assert (
            await su.fetchval(
                "SELECT count(*) FROM audit_log WHERE action='job.documents.rejected' AND entity_id=$1",
                UUID(doc),
            )
            == 1
        )


async def test_declared_checksum_and_size_must_match_what_arrived(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person], su: asyncpg.Connection
) -> None:
    org, admin, _ = world
    r = await dclient.post(f"{API}/documents/uploads", json=request(org, PDF), headers=admin.headers())
    other = PDF.replace(b"1.4", b"1.7")  # same length, different bytes: the checksum catches it
    await put(r.json()["upload"]["url"], r.json()["upload"]["headers"], other)
    doc = r.json()["document_id"]
    await dclient.post(f"{API}/documents/{doc}/complete", headers=admin.headers())
    await run_once(stack)
    assert await su.fetchval("SELECT scan_status FROM documents WHERE id=$1", UUID(doc)) == "rejected"
    assert (
        await su.fetchval(
            "SELECT after->>'reason' FROM audit_log WHERE action='job.documents.rejected' AND entity_id=$1",
            UUID(doc),
        )
        == "checksum_mismatch"
    )
    r = await dclient.post(f"{API}/documents/uploads", json=request(org, PDF), headers=admin.headers())
    await put(r.json()["upload"]["url"], r.json()["upload"]["headers"], PDF + b"x")
    assert (
        await dclient.post(f"{API}/documents/{r.json()['document_id']}/complete", headers=admin.headers())
    ).status_code == 422


async def test_complete_before_the_file_arrives_is_409(
    dclient: httpx.AsyncClient, world: tuple[Org, Person, Person]
) -> None:
    org, admin, _ = world
    r = await dclient.post(f"{API}/documents/uploads", json=request(org, PDF), headers=admin.headers())
    done = await dclient.post(f"{API}/documents/{r.json()['document_id']}/complete", headers=admin.headers())
    assert done.status_code == 409 and done.json()["code"] == "upload_missing"


async def test_scanner_down_leaves_the_file_pending_until_it_returns(
    dclient: httpx.AsyncClient,
    stack: Services,
    world: tuple[Org, Person, Person],
    clamd_port: int,
    su: asyncpg.Connection,
) -> None:
    """AC-07-19, F-5: never clean on error."""
    org, admin, _ = world
    working = stack.scanner
    stack.scanner = Clamd(
        Settings(env="test", clamav_host="127.0.0.1", clamav_port=1)
    )  # nothing listens here
    doc = await upload(dclient, stack, admin, org, scan=False)
    msgs = [m for m in await stack.queue.receive(1) if m]
    assert await process(msgs[0], stack) == "retry"
    assert await su.fetchval("SELECT scan_status FROM documents WHERE id=$1", UUID(doc)) == "pending"
    assert (
        await dclient.post(f"{API}/documents/{doc}/download-url", headers=admin.headers())
    ).status_code == 409
    stack.scanner = working
    await stack.queue.retry_later(msgs[0].receipt, 0)
    await asyncio.sleep(1.1)
    assert await run_once(stack) == 1
    assert await su.fetchval("SELECT scan_status FROM documents WHERE id=$1", UUID(doc)) == "clean"


async def test_versions_keep_the_old_file_downloadable(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person]
) -> None:
    """AC-07-12"""
    org, admin, _ = world
    v1 = await upload(dclient, stack, admin, org)
    v2 = await upload(dclient, stack, admin, org, PDF + b"%v2\n", replaces_document_id=v1)
    h = admin.headers()
    current = (await dclient.get(f"{API}/documents?owner_type=company&limit=100", headers=h)).json()["items"]
    assert [d["id"] for d in current if d["id"] in {v1, v2}] == [v2]
    allv = (await dclient.get(f"{API}/documents/{v2}/versions", headers=h)).json()["items"]
    assert [(d["id"], d["version"], d["is_current"]) for d in allv] == [(v2, 2, True), (v1, 1, False)]
    assert (await dclient.get(f"{API}/documents/{v1}/versions", headers=h)).json()["items"] == allv
    assert (await dclient.post(f"{API}/documents/{v1}/download-url", headers=h)).status_code == 200
    stale = await dclient.post(
        f"{API}/documents/uploads", json=request(org, PDF, replaces_document_id=v1), headers=h
    )
    assert stale.status_code == 409


async def test_other_companies_cannot_see_or_download(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person], seed: Seeder
) -> None:
    """AC-07-09"""
    org, admin, _ = world
    doc = await upload(dclient, stack, admin, org)
    other = await seed.org("o9.example")
    stranger = await seed.user("company", other)
    h = stranger.headers()
    assert (await dclient.post(f"{API}/documents/{doc}/download-url", headers=h)).status_code == 404
    assert (await dclient.get(f"{API}/documents/{doc}", headers=h)).status_code == 404
    assert (await dclient.delete(f"{API}/documents/{doc}", headers=h)).status_code == 404
    assert (await dclient.get(f"{API}/documents/{doc}/versions", headers=h)).status_code == 404
    assert (await dclient.post(f"{API}/documents/{doc}/complete", headers=h)).status_code == 404
    assert (await dclient.get(f"{API}/documents", headers=h)).json()["items"] == []


async def test_delete_hides_the_document_and_keeps_the_row(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-07-16"""
    org, admin, reporter = world
    doc = await upload(dclient, stack, admin, org)
    assert (await dclient.delete(f"{API}/documents/{doc}", headers=reporter.headers())).status_code == 403
    assert (await dclient.delete(f"{API}/documents/{doc}", headers=admin.headers())).status_code == 204
    assert (
        await dclient.post(f"{API}/documents/{doc}/download-url", headers=admin.headers())
    ).status_code == 404
    ids = [
        d["id"]
        for d in (await dclient.get(f"{API}/documents?limit=100", headers=admin.headers())).json()["items"]
    ]
    assert doc not in ids
    assert await su.fetchval("SELECT deleted_at IS NOT NULL FROM documents WHERE id=$1", UUID(doc))


async def test_permissions_and_categories(
    dclient: httpx.AsyncClient, world: tuple[Org, Person, Person]
) -> None:
    """AC-07-11, 14, 15"""
    org, admin, reporter = world
    assert (
        await dclient.post(f"{API}/documents/uploads", json=request(org, PDF), headers=reporter.headers())
    ).status_code == 403
    cats = (await dclient.get(f"{API}/document-categories", headers=admin.headers())).json()["items"]
    counts = {a: sum(c["attached_to"] == a for c in cats) for a in ("policy", "claim", "company")}
    assert counts == {"policy": 4, "claim": 6, "company": 5}
    fire = next(c for c in cats if c["name"] == "Fire NOC")
    assert fire["attached_to"] == "company" and fire["tracks_expiry"] is True
    ok = await dclient.post(
        f"{API}/documents/uploads",
        json=request(org, PDF, category_id=fire["id"], expiry_date="2027-03-31"),
        headers=admin.headers(),
    )
    assert ok.status_code == 201
    policy_cat = next(c for c in cats if c["attached_to"] == "policy")
    bad = await dclient.post(
        f"{API}/documents/uploads",
        json=request(org, PDF, category_id=policy_cat["id"]),
        headers=admin.headers(),
    )
    assert bad.status_code == 422 and bad.json()["code"] == "category_mismatch"
    exp = await dclient.post(
        f"{API}/documents/uploads", json=request(org, PDF, expiry_date="2027-03-31"), headers=admin.headers()
    )
    assert exp.status_code == 422
    assert (
        await dclient.get(f"{API}/document-categories?attached_to=nope", headers=admin.headers())
    ).status_code == 422


async def test_expiry_filter_lists_dated_documents(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person]
) -> None:
    """AC-07-13 (API part)"""
    org, admin, _ = world
    cats = (
        await dclient.get(f"{API}/document-categories?attached_to=company", headers=admin.headers())
    ).json()["items"]
    fire = next(c for c in cats if c["name"] == "Fire NOC")
    doc = await upload(dclient, stack, admin, org, category_id=fire["id"], expiry_date="2027-03-31")
    soon = (
        await dclient.get(f"{API}/documents?expiring_before=2027-04-01&limit=100", headers=admin.headers())
    ).json()["items"]
    later = (
        await dclient.get(f"{API}/documents?expiring_before=2027-03-30&limit=100", headers=admin.headers())
    ).json()["items"]
    assert doc in {d["id"] for d in soon} and doc not in {d["id"] for d in later}
    assert next(d for d in soon if d["id"] == doc)["expiry_date"] == "2027-03-31"


async def test_platform_downloads_with_a_grant_in_at_most_60_seconds(
    dclient: httpx.AsyncClient,
    stack: Services,
    world: tuple[Org, Person, Person],
    seed: Seeder,
    su: asyncpg.Connection,
) -> None:
    """AC-07-18, U-4"""
    org, admin, _ = world
    platform = await seed.user("platform")
    doc = await upload(dclient, stack, admin, org)
    h = platform.headers(org.company)
    assert (
        await dclient.post(f"{API}/documents/{doc}/download-url", headers=h)
    ).status_code == 404  # no grant
    await su.execute(
        "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,granted_by)"
        " VALUES('company',$1,$2,'read_only',$3,'help',$4)",
        org.group, org.company, datetime.now(UTC) + timedelta(hours=2), admin.id,
    )  # fmt: skip
    r = await dclient.post(f"{API}/documents/{doc}/download-url", headers=h)
    assert r.status_code == 200 and r.json()["expires_in"] == 60
    assert parse_qs(urlparse(r.json()["url"]).query)["X-Amz-Expires"] == ["60"]
    up = await dclient.post(f"{API}/documents/uploads", json=request(org, PDF), headers=h)
    assert up.status_code == 403


async def test_platform_url_never_outlives_the_grant(
    dclient: httpx.AsyncClient,
    stack: Services,
    world: tuple[Org, Person, Person],
    seed: Seeder,
    su: asyncpg.Connection,
) -> None:
    org, admin, _ = world
    platform = await seed.user("platform")
    doc = await upload(dclient, stack, admin, org)
    await su.execute("SET session_replication_role=replica")
    await su.execute(
        "INSERT INTO support_grants(scope,group_id,company_id,mode,starts_at,ends_at,reason,granted_by)"
        " VALUES('company',$1,$2,'read_only',now()-interval '1 hour',now()+interval '25 seconds','help',$3)",
        org.group, org.company, admin.id,
    )  # fmt: skip
    await su.execute("SET session_replication_role=origin")
    r = await dclient.post(f"{API}/documents/{doc}/download-url", headers=platform.headers(org.company))
    assert r.status_code == 200 and 20 <= r.json()["expires_in"] <= 25


async def test_reporter_sees_only_own_plant_photos(
    dclient: httpx.AsyncClient, stack: Services, su: asyncpg.Connection, seed: Seeder
) -> None:
    """AC-07-11, AC-07-20: photos on incidents, restricted by plant."""
    cat = await build(su)
    cell1, cell2 = cat.cells[0][0][0], cat.cells[0][0][1]
    org = Org(cell1.group, cell1.company, "X", "Y")
    plant1, plant2 = cell1.id("plants"), cell2.id("plants")
    reporter = await seed.user(
        "company",
        org,
        admin=False,
        permissions=("policies.view", "incidents.report"),
        plant_scoped=True,
        plants=(plant1,),
    )
    admin = await seed.user("company", org)
    await seed.user("company", org)
    photo = b"\xff\xd8\xff\xe0 jpeg bytes"
    mime = {"file_name": "p.jpg", "mime": "image/jpeg"}

    def body(cell: Cell) -> dict[str, object]:
        return {
            **request(org, photo),
            **mime,
            "owner_type": "incident",
            "owner_id": str(cell.id("incidents")),
        }

    ok = await dclient.post(f"{API}/documents/uploads", json=body(cell1), headers=reporter.headers())
    assert ok.status_code == 201, ok.text
    foreign = await dclient.post(f"{API}/documents/uploads", json=body(cell2), headers=reporter.headers())
    assert foreign.status_code == 404
    other_photo = await dclient.post(f"{API}/documents/uploads", json=body(cell2), headers=admin.headers())
    assert other_photo.status_code == 201
    not_photo = await dclient.post(
        f"{API}/documents/uploads",
        json={**body(cell1), "file_name": "a.pdf", "mime": "application/pdf"},
        headers=reporter.headers(),
    )
    assert not_photo.status_code == 422
    listed = (
        await dclient.get(f"{API}/documents?owner_type=incident&limit=100", headers=reporter.headers())
    ).json()["items"]
    assert str(other_photo.json()["document_id"]) not in {d["id"] for d in listed}
    assert (
        await dclient.get(f"{API}/documents/{other_photo.json()['document_id']}", headers=reporter.headers())
    ).status_code == 404
    del plant2


async def test_download_names_cannot_break_out_of_the_header() -> None:
    """F-7"""
    for name in ['a"b.pdf', "x\r\nSet-Cookie: a=b.pdf", "résumé ✓.pdf", "../../etc/passwd"]:
        h = attachment_disposition(name)
        assert h.startswith("attachment;") and "\r" not in h and "\n" not in h
        assert h.count('"') == 2


# ---- worker -------------------------------------------------------------------------------------------


async def test_worker_ignores_tenant_fields_in_the_message_and_drops_unknown_jobs(
    dclient: httpx.AsyncClient,
    stack: Services,
    world: tuple[Org, Person, Person],
    seed: Seeder,
    su: asyncpg.Connection,
) -> None:
    """W-1, W-4"""
    org, admin, _ = world
    other = await seed.org("o10.example")
    doc = await upload(dclient, stack, admin, org, scan=False)
    await stack.queue.send("scan_document", UUID(doc))
    import json

    import boto3 as b

    sqs = b.client("sqs", endpoint_url=stack.storage._s.s3_endpoint_url, region_name="ap-south-1")
    sqs.send_message(
        QueueUrl=stack.queue.url,
        MessageBody=json.dumps(
            {
                "job": "scan_document",
                "id": doc,
                "company_id": str(other.company),
                "group_id": str(other.group),
            }
        ),
    )
    sqs.send_message(
        QueueUrl=stack.queue.url, MessageBody=json.dumps({"job": "no_such_job", "id": str(uuid4())})
    )
    sqs.send_message(QueueUrl=stack.queue.url, MessageBody="not json")
    handled = 0
    for _ in range(4):
        handled += await run_once(stack)
    assert handled >= 4  # three deliveries of the scan (one effect) and the unknown job; junk is deleted
    rows = await su.fetch(
        "SELECT action FROM audit_log WHERE entity_id=$1 AND action LIKE 'job.%'", UUID(doc)
    )
    assert [r["action"] for r in rows] == ["job.documents.clean"]
    assert (
        await su.fetchval(
            "SELECT company_id FROM audit_log WHERE entity_id=$1 AND action='job.documents.clean'", UUID(doc)
        )
        == org.company
    )
    assert await su.fetchval(
        "SELECT actor_id IS NULL AND request_id IS NOT NULL FROM audit_log"
        " WHERE entity_id=$1 AND action='job.documents.clean'",
        UUID(doc),
    )


async def test_a_failing_job_is_retried_with_growing_delay_and_logs_no_values(
    stack: Services, caplog: pytest.LogCaptureFixture
) -> None:
    name = f"boom_{uuid4().hex[:6]}"

    @job(name)
    async def boom(msg: Message, svc: Services) -> None:
        raise RuntimeError("secret-canary-value")

    await stack.queue.send(name, uuid4())
    msg = next(m for m in await stack.queue.receive(1) if m)
    with caplog.at_level("ERROR"):
        assert await process(msg, stack) == "failed"
    assert "secret-canary-value" not in caplog.text
    from app.jobs.worker import backoff

    assert [backoff(n) for n in (1, 2, 3, 4, 5, 9)] == [30, 60, 120, 240, 480, 900]
    with pytest.raises(ValueError):
        job(name)(boom)
    del REGISTRY[name]


async def test_readiness_probes(stack: Services, clamd_port: int) -> None:
    await stack.storage.ping()
    await stack.queue.ping()
    await stack.scanner.ping()
    bad = Settings(env="test", clamav_host="127.0.0.1", clamav_port=1)
    with pytest.raises(Exception):  # noqa: B017
        await Clamd(bad).ping()


# ---- ERP file reader (D-027) -------------------------------------------------------------------------


async def test_erp_reader_serves_clean_files_under_the_callers_rls_and_within_the_bound(
    dclient: httpx.AsyncClient,
    stack: Services,
    world: tuple[Org, Person, Person],
    seed: Seeder,
    su: asyncpg.Connection,
) -> None:
    from app.modules.documents.reader import DocumentFileReader

    org, admin, _ = world
    client_app = dclient.app  # type: ignore[attr-defined]
    client_app.state.erp_files = DocumentFileReader(stack.storage)
    csv = b"a,b\n1,2\n"
    clean = await upload(dclient, stack, admin, org, csv, name="stock.csv", mime="text/csv")
    pending = await upload(dclient, stack, admin, org, csv + b"x", name="p.csv", mime="text/csv", scan=False)
    other = await seed.org("erp.example")
    stranger = await seed.user("company", other)
    url = f"{API}/erp/feeds/org/inspect"
    feeds = (await dclient.get(f"{API}/erp/feeds", headers=admin.headers())).json()
    assert feeds  # the router is wired
    ok = await dclient.post(url, json={"document_id": clean}, headers=admin.headers())
    assert ok.status_code != 404 and ok.status_code != 503, (
        ok.text
    )  # read worked; parsing is the ERP module's concern
    assert (
        await dclient.post(url, json={"document_id": clean}, headers=stranger.headers())
    ).status_code == 404
    gone = await dclient.post(url, json={"document_id": str(uuid4())}, headers=admin.headers())
    assert gone.status_code == 404
    blocked = await dclient.post(url, json={"document_id": pending}, headers=admin.headers())
    assert blocked.status_code == 409 and blocked.json()["code"] == "scan_pending"
    from app.core.context import TenantContext
    from app.core.db import tenant_session
    from app.core.errors import Problem
    from app.core.session import Principal, RequestContext

    ctx = TenantContext(admin.id, "company", org.group, org.company)
    async with tenant_session(ctx) as sess:
        rc = RequestContext(
            sess,
            ctx,
            Principal(admin.id, uuid4(), "company", org.group, org.company, True, frozenset()),
            org.company,
        )
        reader = DocumentFileReader(stack.storage)
        assert (await reader.read(rc, UUID(clean), max_bytes=1000)).content == csv
        with pytest.raises(Problem) as big:
            await reader.read(rc, UUID(clean), max_bytes=len(csv) - 1)
        assert big.value.status == 413


async def test_swap_after_the_head_serves_the_scanned_version(
    dclient: httpx.AsyncClient, stack: Services, world: tuple[Org, Person, Person], su: asyncpg.Connection
) -> None:
    """F-2: the worker pins the S3 VersionId. A file swapped in during the scan is never what is served."""
    org, admin, _ = world

    class Swapping(Storage):
        async def read(self, key: str, version_id: str | None, limit: int = 26 * 1024 * 1024) -> bytes:
            async with self._client() as c:  # the attacker's second PUT lands after the HEAD, before the read
                await c.put_object(Bucket=self.bucket, Key=key, Body=EICAR + b"\n")
            return await super().read(key, version_id, limit)

    stack.storage = Swapping(stack.storage._s)
    doc = await upload(dclient, stack, admin, org)
    assert await su.fetchval("SELECT scan_status FROM documents WHERE id=$1", UUID(doc)) == "clean"
    dclient.app.state.storage = Storage(stack.storage._s)  # type: ignore[attr-defined]
    dl = await dclient.post(f"{API}/documents/{doc}/download-url", headers=admin.headers())
    async with httpx.AsyncClient() as c:
        assert (await c.get(dl.json()["url"])).content == PDF  # the version that was scanned, not the swap
    quarantine = await su.fetchval("SELECT s3_key FROM documents WHERE id=$1", UUID(doc))
    listed = boto3.client("s3", endpoint_url=stack.storage._s.s3_endpoint_url, region_name="ap-south-1")
    left = listed.list_object_versions(Bucket=BUCKET, Prefix="quarantine/" + quarantine)
    assert not left.get("Versions") and not left.get("DeleteMarkers")  # the swapped copy is gone too


async def test_claim_documents_need_a_claims_permission(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """Security re-check: policies.view alone never opens claim files."""
    org = await seed.org()
    reporter = await seed.user("company", org, admin=False, permissions=("policies.view", "incidents.report"))
    handler = await seed.user("company", org, admin=False, permissions=("policies.view", "claims.work"))
    await su.execute(
        "SET session_replication_role = replica"
    )  # claims are not built yet: skip the owner check
    doc = await su.fetchval(
        "INSERT INTO documents(group_id,company_id,owner_type,owner_id,file_name,s3_key,mime,size_bytes,"
        "sha256,version,scan_status) VALUES($1,$2,'claim',$3,'c.pdf',$4,'application/pdf',10,$5,1,'clean')"
        " RETURNING id",
        org.group, org.company, uuid4(), f"g/{org.group}/c/{org.company}/claim/{uuid4()}", b"\0" * 32,
    )  # fmt: skip
    await su.execute("SET session_replication_role = DEFAULT")
    h = {"X-Company-Id": str(org.company)}
    denied = await client.get(f"/api/v1/documents/{doc}", headers={**reporter.headers(), **h})
    assert denied.status_code == 404
    listed = await client.get("/api/v1/documents", headers={**reporter.headers(), **h})
    assert listed.status_code == 200 and listed.json()["items"] == []
    allowed = await client.get(f"/api/v1/documents/{doc}", headers={**handler.headers(), **h})
    assert allowed.status_code == 200


def test_pdf_name_escapes_do_not_hide_javascript() -> None:
    from app.modules.documents.content import Rejected, check_content

    with pytest.raises(Rejected):
        check_content("pdf", b"%PDF-1.7\n1 0 obj << /S /Java#53cript /JS (x) >> endobj")
