"""Documents: upload start, completion, list, versions, download URL, delete.

The API never touches file bytes. It records a pending row, signs a PUT to the quarantine prefix and, when
the browser reports the upload done, queues a scan. The worker (app.jobs.documents) decides clean or
infected. A URL is signed only after the row is read under RLS and the file is clean (F-6)."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.errors import Problem
from app.core.pagination import make_page
from app.core.queue import JobQueue
from app.core.session import RequestContext
from app.core.storage import DOWNLOAD_SECONDS, PLATFORM_DOWNLOAD_SECONDS, Storage
from app.modules.common import forbidden, not_found
from app.modules.documents import content
from app.modules.documents.schemas import (
    CategoryList,
    CategoryOut,
    DocumentOut,
    DocumentPage,
    DownloadUrl,
    SignedUpload,
    UploadRequest,
    UploadStarted,
    VersionList,
)
from app.modules.tenancy.service import _PAGE, page_args
from app.modules.users.service import company_scope

_OWNER_TABLE = {"policy": "policies", "claim": "claims", "incident": "incidents"}
_COLS = (
    "d.id, d.owner_type, d.owner_id, d.category_id, d.file_name, d.mime, d.size_bytes, d.scan_status,"
    " d.version, d.replaces_document_id, d.expiry_date, d.uploaded_by, d.created_at,"
    " NOT EXISTS (SELECT 1 FROM documents n WHERE n.replaces_document_id = d.id"
    "   AND n.deleted_at IS NULL) AS is_current"
)


def _need(rc: RequestContext, code: str) -> None:
    """Platform people never upload or delete here; everyone else needs the permission."""
    if rc.principal.tier == "platform" or code not in rc.principal.permissions:
        raise forbidden()


def _out(r: object) -> DocumentOut:
    return DocumentOut(**r._mapping)  # type: ignore[attr-defined]


async def _owner_exists(rc: RequestContext, owner_type: str, owner_id: UUID) -> None:
    if owner_type == "company":
        if owner_id != rc.require_company():
            raise not_found()
        return
    table = _OWNER_TABLE[owner_type]
    row = await rc.session.execute(
        text(f"SELECT 1 FROM {table} WHERE id = :i AND deleted_at IS NULL"),  # noqa: S608  # nosec B608
        {"i": owner_id},
    )
    if row.first() is None:
        raise not_found()


async def start_upload(rc: RequestContext, storage: Storage, body: UploadRequest) -> UploadStarted:
    ext = content.extension(body.file_name)
    kind = content.TYPES.get(ext)
    if kind is None:
        raise Problem(422, "type_not_allowed", "This file type is not accepted.")
    if body.mime.lower() != kind.mime:
        raise Problem(422, "mime_mismatch", "The file type does not match its name.")
    if body.size_bytes > content.size_limit(ext):
        raise Problem(422, "too_large", "The file is larger than the limit for its type.")
    if body.owner_type == "incident":
        _need(rc, "incidents.report")
        if not kind.photo:
            raise Problem(422, "photos_only", "Only photos can be added to an incident.")
    else:
        _need(rc, "documents.upload")
    scope = await company_scope(rc)
    await _owner_exists(rc, body.owner_type, body.owner_id)
    version, replaces = 1, None
    if body.category_id is not None:
        cat = (
            await rc.session.execute(
                text("SELECT attached_to, tracks_expiry FROM document_categories WHERE id = :i"),
                {"i": body.category_id},
            )
        ).first()
        if cat is None or cat.attached_to != body.owner_type:
            raise Problem(422, "category_mismatch", "This category does not belong to this kind of record.")
        if body.expiry_date is not None and not cat.tracks_expiry:
            raise Problem(422, "expiry_not_tracked", "This category does not track an expiry date.")
    elif body.expiry_date is not None:
        raise Problem(422, "expiry_not_tracked", "Choose a category that tracks an expiry date.")
    if body.replaces_document_id is not None:
        # Lock the version being replaced first, so two uploads cannot both become the next version.
        await rc.session.execute(
            text("SELECT 1 FROM documents WHERE id = :i AND deleted_at IS NULL FOR UPDATE"),
            {"i": body.replaces_document_id},
        )
        prior = (
            await rc.session.execute(
                text(
                    "SELECT version, owner_type, owner_id, category_id,"
                    " EXISTS (SELECT 1 FROM documents n WHERE n.replaces_document_id = d.id"
                    "   AND n.deleted_at IS NULL) AS replaced FROM documents d"
                    " WHERE d.id = :i AND d.deleted_at IS NULL"
                ),
                {"i": body.replaces_document_id},
            )
        ).first()
        if prior is None or (prior.owner_type, prior.owner_id) != (body.owner_type, body.owner_id):
            raise not_found()
        if prior.replaced:
            raise Problem(409, "not_current", "A newer version already exists.")
        version, replaces = prior.version + 1, body.replaces_document_id
    doc_id = uuid4()
    key = f"quarantine/g/{scope.group_id}/c/{scope.company_id}/{body.owner_type}/{uuid4()}"
    await rc.session.execute(
        text(
            "INSERT INTO documents (id, group_id, company_id, owner_type, owner_id, category_id, file_name,"
            " s3_key, mime, size_bytes, sha256, version, replaces_document_id, expiry_date, uploaded_by)"
            " VALUES (:id, :g, :c, :ot, :oi, :cat, :fn, :k, :m, :s, :h, :v, :r, :e, :u)"
        ),
        {
            "id": doc_id, "g": scope.group_id, "c": scope.company_id, "ot": body.owner_type,
            "oi": body.owner_id, "cat": body.category_id, "fn": body.file_name, "k": key, "m": kind.mime,
            "s": body.size_bytes, "h": bytes.fromhex(body.sha256), "v": version, "r": replaces,
            "e": body.expiry_date, "u": rc.principal.user_id,
        },
    )  # fmt: skip
    signed = await storage.presign_put(
        key, size=body.size_bytes, content_type=kind.mime, sha256_hex=body.sha256
    )
    await rc.audit(
        "documents.upload_url", "documents", doc_id,
        after={"owner_type": body.owner_type, "size_bytes": body.size_bytes, "version": version},
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return UploadStarted(
        document_id=doc_id,
        upload=SignedUpload(url=signed.url, headers=signed.headers, expires_in=signed.expires_in),
    )


async def complete_upload(rc: RequestContext, storage: Storage, queue: JobQueue, doc_id: UUID) -> DocumentOut:
    doc = await get(rc, doc_id)
    if doc.scan_status != "pending":
        return doc
    _need(rc, "incidents.report" if doc.owner_type == "incident" else "documents.upload")
    key = (
        await rc.session.execute(text("SELECT s3_key FROM documents WHERE id = :i"), {"i": doc_id})
    ).scalar_one()
    info = await storage.head(key)
    if info is None:
        raise Problem(409, "upload_missing", "The file has not arrived yet. Upload it, then try again.")
    if info.size != doc.size_bytes:
        raise Problem(422, "size_mismatch", "The uploaded file is not the size that was declared.")
    await queue.send("scan_document", doc_id, rc.ctx.request_id)
    await rc.audit(
        "documents.upload_complete", "documents", doc_id,
        company_id=rc.company_id, group_id=rc.principal.group_id,
    )  # fmt: skip
    return doc


# Who may read a document depends on what it is attached to. Having one kind of access never opens another:
# a plant reporter (policies.view) cannot read claim files, for instance.
READ_PERMISSIONS: dict[str, frozenset[str]] = {
    "policy": frozenset({"policies.view"}),
    "company": frozenset({"policies.view"}),
    "claim": frozenset(
        {"claims.work", "claims.email", "claims.approve_submission", "claims.confirm_settlement"}
    ),
    "incident": frozenset({"incidents.report", "incidents.review"}),
    "template": frozenset({"data.upload"}),
    "sync_run": frozenset({"data.upload"}),
}


def readable_owner_types(rc: RequestContext) -> list[str]:
    if rc.principal.tier == "platform":
        return list(READ_PERMISSIONS)
    have = set(rc.principal.permissions)
    return [kind for kind, needed in READ_PERMISSIONS.items() if needed & have]


async def get(rc: RequestContext, doc_id: UUID) -> DocumentOut:
    row = (
        await rc.session.execute(
            text(f"SELECT {_COLS} FROM documents d WHERE d.id = :i AND d.deleted_at IS NULL"),  # noqa: S608  # nosec B608
            {"i": doc_id},
        )
    ).first()
    if row is None or row.owner_type not in readable_owner_types(rc):
        raise not_found()
    return _out(row)


async def list_documents(
    rc: RequestContext, limit: int, cursor: str | None, *, owner_type: str | None, owner_id: UUID | None,
    category_id: UUID | None, expiring_before: date | None, all_versions: bool,
) -> DocumentPage:  # fmt: skip
    where = (
        " AND d.owner_type = ANY(CAST(:allowed AS text[]))"  # noqa: S608  # nosec B608
        " AND (CAST(:ot AS text) IS NULL OR d.owner_type = :ot)"
        " AND (CAST(:oi AS uuid) IS NULL OR d.owner_id = :oi)"
        " AND (CAST(:cat AS uuid) IS NULL OR d.category_id = :cat)"
        " AND (CAST(:exp AS date) IS NULL OR d.expiry_date <= :exp)"
        + ("" if all_versions else " AND NOT EXISTS (SELECT 1 FROM documents n WHERE n.replaces_document_id"
           " = d.id AND n.deleted_at IS NULL)")
    )  # fmt: skip
    rows = (
        await rc.session.execute(
            text(f"SELECT {_COLS} FROM documents d WHERE d.deleted_at IS NULL" + where + _PAGE.format(c="d")),  # noqa: S608  # nosec B608
            {"allowed": readable_owner_types(rc), "ot": owner_type, "oi": owner_id, "cat": category_id,
             "exp": expiring_before, **page_args(cursor, limit)},
        )
    ).all()  # fmt: skip
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return DocumentPage(items=[_out(r) for r in page.items], next_cursor=page.next_cursor)


async def versions(rc: RequestContext, doc_id: UUID) -> VersionList:
    await get(rc, doc_id)
    rows = (
        await rc.session.execute(
            text(
                "WITH RECURSIVE up AS (SELECT id, replaces_document_id FROM documents WHERE id = :i"  # noqa: S608  # nosec B608
                "  UNION SELECT d.id, d.replaces_document_id FROM documents d"
                "  JOIN up ON d.id = up.replaces_document_id),"
                " root AS (SELECT id FROM up WHERE replaces_document_id IS NULL),"
                " chain AS (SELECT id FROM root UNION SELECT d.id FROM documents d JOIN chain c"
                "  ON d.replaces_document_id = c.id)"
                f" SELECT {_COLS} FROM documents d JOIN chain ON chain.id = d.id"
                " WHERE d.deleted_at IS NULL ORDER BY d.version DESC"
            ),
            {"i": doc_id},
        )
    ).all()
    return VersionList(items=[_out(r) for r in rows])


async def _platform_seconds(rc: RequestContext) -> int:
    """Platform URLs last at most 60 s and never past the end of the grant (U-4, AC-07-18)."""
    left = (
        await rc.session.execute(
            text(
                "SELECT extract(epoch FROM max(ends_at) - now()) FROM support_grants"
                " WHERE revoked_at IS NULL AND starts_at <= now() AND ends_at > now()"
                " AND deleted_at IS NULL AND (company_id = :c OR (scope = 'group' AND group_id ="
                " (SELECT group_id FROM companies WHERE id = :c)))"
            ),
            {"c": rc.company_id},
        )
    ).scalar_one_or_none()
    if left is None or left <= 0:
        raise forbidden()
    return max(1, min(PLATFORM_DOWNLOAD_SECONDS, int(left)))


async def download_url(rc: RequestContext, storage: Storage, doc_id: UUID) -> DownloadUrl:
    row = (
        await rc.session.execute(
            text(
                "SELECT s3_key, file_name, mime, scan_status, owner_type FROM documents"
                " WHERE id = :i AND deleted_at IS NULL"
            ),
            {"i": doc_id},
        )
    ).first()
    if row is None:
        raise not_found()
    if row.owner_type not in readable_owner_types(rc):
        raise forbidden()
    if row.scan_status == "pending":
        raise Problem(409, "scan_pending", "The file is still being checked.")
    if row.scan_status != "clean":
        raise Problem(410, "file_unavailable", "This file is not available.")
    seconds = await _platform_seconds(rc) if rc.principal.tier == "platform" else DOWNLOAD_SECONDS
    url = await storage.presign_get(
        row.s3_key, file_name=row.file_name, content_type=row.mime, expires=seconds
    )
    await rc.audit(
        "documents.download_url", "documents", doc_id, after={"expires_in": seconds},
        company_id=rc.company_id, group_id=(await company_scope(rc)).group_id,
    )  # fmt: skip
    return DownloadUrl(url=url, expires_at=datetime.now(UTC) + timedelta(seconds=seconds), expires_in=seconds)


async def delete(rc: RequestContext, doc_id: UUID) -> None:
    doc = await get(rc, doc_id)
    _need(rc, "incidents.report" if doc.owner_type == "incident" else "documents.upload")
    await rc.session.execute(text("UPDATE documents SET deleted_at = now() WHERE id = :i"), {"i": doc_id})
    await rc.audit(
        "documents.delete", "documents", doc_id,
        before={"owner_type": doc.owner_type, "version": doc.version},
        company_id=rc.company_id, group_id=rc.principal.group_id,
    )  # fmt: skip


async def categories(rc: RequestContext, attached_to: str | None) -> CategoryList:
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, attached_to, name, tracks_expiry FROM document_categories"
                " WHERE deleted_at IS NULL AND (CAST(:a AS text) IS NULL OR attached_to = :a)"
                " ORDER BY attached_to, name"
            ),
            {"a": attached_to},
        )
    ).all()
    return CategoryList(items=[CategoryOut(**r._mapping) for r in rows])
