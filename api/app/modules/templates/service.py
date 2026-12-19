"""STAGE-10: the template library.

Anonymity (C-09). Companies never read `template_submissions` of other companies, and the shared
`template_versions` table holds nothing about the submitter. On approval the file is copied to
`shared/templates/<random>/template-v<n>.<ext>`: the key and the file name carry no company or group ID.
Nothing returned to a company, no notification and no audit row written for approval names the submitter.
Platform's queue also leaves the company out: reviewers judge the file, not the sender."""

import asyncio
from typing import Final, Protocol
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.errors import Problem
from app.core.pagination import make_page
from app.core.session import RequestContext
from app.modules.common import forbidden, not_found
from app.modules.documents import content
from app.modules.templates.extract import Findings, scan_file
from app.modules.templates.schemas import (
    ChecksOut,
    InsurerRef,
    PolicyTypeRef,
    QueueItem,
    QueuePage,
    ReviewOut,
    SubmissionOut,
    SubmissionPage,
    TemplateDownload,
    TemplateOut,
    TemplatePage,
    TemplateSlotIn,
)
from app.modules.tenancy.service import _PAGE, page_args
from app.modules.users.service import company_scope

ALLOWED_EXT: Final = frozenset({"pdf", "docx", "xlsx"})
MAX_BYTES: Final = content.DOC_LIMIT
DOWNLOAD_SECONDS: Final = 300
REVIEW_DOWNLOAD_SECONDS: Final = 60
NOTIFY_JOB: Final = "notify_template_approved"


class BlobStore(Protocol):
    """The part of app.core.storage.Storage used here."""

    async def read(self, key: str, version_id: str | None, limit: int = ...) -> bytes: ...

    async def copy(self, src_key: str, src_version: str | None, dst_key: str) -> None: ...

    async def presign_get(
        self, key: str, *, file_name: str, content_type: str, version_id: str | None = None, expires: int
    ) -> str: ...


class JobSender(Protocol):
    async def send(self, job: str, record_id: UUID, request_id: UUID | None = None) -> None: ...


_SLOT = (
    "SELECT t.id, t.created_at, ci.document_name, pt.id AS pt_id, pt.code AS pt_code, pt.name AS pt_name,"
    " i.id AS ins_id, i.name AS ins_name, v.version_no, v.file_name, v.mime, v.size_bytes,"
    " v.reviewed_at AS approved_at FROM templates t"
    " JOIN checklist_items ci ON ci.id = t.checklist_item_id"
    " JOIN policy_types pt ON pt.id = ci.policy_type_id"
    " LEFT JOIN insurers i ON i.id = t.insurer_id"
    " LEFT JOIN template_versions v ON v.id = t.current_version_id AND v.status = 'approved'"
)


def _refs(r: object) -> tuple[PolicyTypeRef, InsurerRef | None]:
    row = r._mapping  # type: ignore[attr-defined]
    ins = InsurerRef(id=row["ins_id"], name=row["ins_name"]) if row["ins_id"] else None
    return PolicyTypeRef(id=row["pt_id"], code=row["pt_code"], name=row["pt_name"]), ins


def _template(r: object) -> TemplateOut:
    row = r._mapping  # type: ignore[attr-defined]
    pt, ins = _refs(r)
    return TemplateOut(
        id=row["id"], document_name=row["document_name"], policy_type=pt, insurer=ins,
        version_no=row["version_no"], file_name=row["file_name"], mime=row["mime"],
        size_bytes=row["size_bytes"], approved_at=row["approved_at"],
    )  # fmt: skip


def _need_company(rc: RequestContext, code: str) -> None:
    if rc.principal.tier != "company" and rc.principal.tier != "group":
        raise forbidden()
    if code not in rc.principal.permissions:
        raise forbidden()


# ---- company view -------------------------------------------------------------------------------------


async def list_templates(
    rc: RequestContext, limit: int, cursor: str | None, insurer_id: UUID | None, policy_type_id: UUID | None
) -> TemplatePage:
    if rc.principal.tier != "platform" and "policies.view" not in rc.principal.permissions:
        raise forbidden()
    rows = (
        await rc.session.execute(
            text(
                _SLOT + " WHERE t.deleted_at IS NULL"  # nosec B608
                " AND (CAST(:ins AS uuid) IS NULL OR t.insurer_id = :ins)"
                " AND (CAST(:pt AS uuid) IS NULL OR ci.policy_type_id = :pt)" + _PAGE.format(c="t")
            ),
            {"ins": insurer_id, "pt": policy_type_id, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return TemplatePage(items=[_template(r) for r in page.items], next_cursor=page.next_cursor)


async def download(rc: RequestContext, blob: BlobStore, template_id: UUID) -> TemplateDownload:
    if rc.principal.tier != "platform" and "policies.view" not in rc.principal.permissions:
        raise forbidden()
    row = (
        await rc.session.execute(
            text(
                "SELECT v.s3_key, v.file_name, v.mime FROM templates t JOIN template_versions v"
                " ON v.id = t.current_version_id AND v.status = 'approved'"
                " WHERE t.id = :i AND t.deleted_at IS NULL"
            ),
            {"i": template_id},
        )
    ).first()
    if row is None:
        raise not_found()
    url = await blob.presign_get(
        row.s3_key, file_name=row.file_name, content_type=row.mime, expires=DOWNLOAD_SECONDS
    )
    return TemplateDownload(url=url, file_name=row.file_name, expires_in=DOWNLOAD_SECONDS)


_SUB = (
    "SELECT s.id, s.template_id, s.status, s.review_note, s.created_at, s.reviewed_at,"
    " d.scan_status, ci.document_name, pt.id AS pt_id, pt.code AS pt_code, pt.name AS pt_name,"
    " i.id AS ins_id, i.name AS ins_name FROM template_submissions s"
    " JOIN templates t ON t.id = s.template_id JOIN checklist_items ci ON ci.id = t.checklist_item_id"
    " JOIN policy_types pt ON pt.id = ci.policy_type_id LEFT JOIN insurers i ON i.id = t.insurer_id"
    " JOIN documents d ON d.id = s.document_id"
)


def _submission(r: object) -> SubmissionOut:
    row = r._mapping  # type: ignore[attr-defined]
    pt, ins = _refs(r)
    return SubmissionOut(
        id=row["id"], template_id=row["template_id"], document_name=row["document_name"], policy_type=pt,
        insurer=ins, status=row["status"], review_note=row["review_note"], created_at=row["created_at"],
        reviewed_at=row["reviewed_at"], scan_status=row["scan_status"],
    )  # fmt: skip


async def list_submissions(
    rc: RequestContext, limit: int, cursor: str | None, status: str | None
) -> SubmissionPage:
    """The caller's own company only, whatever the database would let a wider tier read."""
    if "policies.view" not in rc.principal.permissions or rc.principal.tier == "platform":
        raise forbidden()
    rows = (
        await rc.session.execute(
            text(
                _SUB + " WHERE s.company_id = :c AND s.deleted_at IS NULL"  # nosec B608
                " AND (CAST(:st AS text) IS NULL OR s.status = :st)" + _PAGE.format(c="s")
            ),
            {"c": rc.require_company(), "st": status, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return SubmissionPage(items=[_submission(r) for r in page.items], next_cursor=page.next_cursor)


async def submit(rc: RequestContext, template_id: UUID, document_id: UUID) -> SubmissionOut:
    _need_company(rc, "documents.upload")
    scope = await company_scope(rc)
    exists = await rc.session.execute(
        text("SELECT 1 FROM templates WHERE id = :i AND deleted_at IS NULL"), {"i": template_id}
    )
    if exists.first() is None:
        raise not_found()
    doc = (
        await rc.session.execute(
            text(
                "SELECT file_name, owner_type, owner_id FROM documents WHERE id = :i AND company_id = :c"
                " AND deleted_at IS NULL"
            ),
            {"i": document_id, "c": scope.company_id},
        )
    ).first()
    if doc is None or doc.owner_type != "company":
        raise not_found()
    if content.extension(doc.file_name) not in ALLOWED_EXT:
        raise Problem(422, "type_not_allowed", "A template must be a PDF, DOCX or XLSX file.")
    pending = await rc.session.execute(
        text(
            "SELECT 1 FROM template_submissions WHERE template_id = :t AND company_id = :c"
            " AND status = 'pending' AND deleted_at IS NULL"
        ),
        {"t": template_id, "c": scope.company_id},
    )
    if pending.first() is not None:
        raise Problem(409, "already_pending", "A version you submitted is still waiting for review.")
    # The file leaves the company vault: owner 'template' is what lets Platform read it for review.
    await rc.session.execute(
        text("UPDATE documents SET owner_type = 'template', owner_id = :t WHERE id = :i"),
        {"t": template_id, "i": document_id},
    )
    sid = uuid4()
    await rc.session.execute(
        text(
            "INSERT INTO template_submissions (id, group_id, company_id, template_id, document_id)"
            " VALUES (:i, :g, :c, :t, :d)"
        ),
        {"i": sid, "g": scope.group_id, "c": scope.company_id, "t": template_id, "d": document_id},
    )
    await rc.audit(
        "template_submissions.create", "template_submissions", sid,
        after={"template_id": str(template_id), "document_id": str(document_id)},
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    row = (await rc.session.execute(text(_SUB + " WHERE s.id = :i"), {"i": sid})).one()  # nosec B608
    return _submission(row)


# ---- platform -----------------------------------------------------------------------------------------


def _platform(rc: RequestContext) -> None:
    if rc.principal.tier != "platform":
        raise forbidden()


async def create_slot(rc: RequestContext, body: TemplateSlotIn) -> TemplateOut:
    _platform(rc)
    item = (
        await rc.session.execute(
            text("SELECT insurer_id FROM checklist_items WHERE id = :i AND deleted_at IS NULL"),
            {"i": body.checklist_item_id},
        )
    ).first()
    if item is None:
        raise not_found()
    if body.insurer_id is not None:
        found = await rc.session.execute(
            text("SELECT 1 FROM insurers WHERE id = :i AND deleted_at IS NULL"), {"i": body.insurer_id}
        )
        if found.first() is None:
            raise not_found()
    taken = await rc.session.execute(
        text(
            "SELECT 1 FROM templates WHERE checklist_item_id = :c AND insurer_id IS NOT DISTINCT FROM"
            " CAST(:i AS uuid) AND deleted_at IS NULL"
        ),
        {"c": body.checklist_item_id, "i": body.insurer_id},
    )
    if taken.first() is not None:
        raise Problem(409, "template_exists", "A template already exists for this item and insurer.")
    tid = uuid4()
    await rc.session.execute(
        text("INSERT INTO templates (id, checklist_item_id, insurer_id) VALUES (:t, :c, :i)"),
        {"t": tid, "c": body.checklist_item_id, "i": body.insurer_id},
    )
    await rc.audit(
        "templates.create", "templates", tid,
        after={"checklist_item_id": str(body.checklist_item_id), "insurer_id": str(body.insurer_id)},
    )  # fmt: skip
    return _template((await rc.session.execute(text(_SLOT + " WHERE t.id = :i"), {"i": tid})).one())  # nosec B608


def _checks(ext: str, scan_status: str, type_ok: bool, f: Findings | None) -> ChecksOut:
    findings = f.kinds if f is not None else []
    counts = (
        {"email": f.emails, "phone": f.phones, "pan": f.pan, "gstin": f.gstin}
        if f is not None and f.scanned
        else {}
    )
    manual = bool(findings)
    return ChecksOut(
        type_ok=type_ok, scan_status=scan_status, findings=findings, counts=counts,
        needs_manual_check=manual, approvable=type_ok and scan_status == "clean",
    )  # fmt: skip


async def _evaluate(blob: BlobStore, ext: str, scan_status: str, s3_key: str) -> ChecksOut:
    """Type by content, scan result, and the personal-data scan. Never trusts a stored result."""
    if ext not in ALLOWED_EXT or scan_status != "clean":
        return _checks(ext, scan_status, False, None)
    try:
        data = await blob.read(s3_key, None, MAX_BYTES)
        content.check_content(ext, data)
    except Exception:  # wrong content, or the object cannot be read: never approvable
        return _checks(ext, scan_status, False, None)
    found = await asyncio.to_thread(scan_file, ext, data)
    return _checks(ext, scan_status, True, found)


_Q = (
    "SELECT s.id, s.template_id, s.status, s.created_at, d.file_name AS doc_name, d.size_bytes,"
    " d.scan_status, d.s3_key, ci.document_name, pt.id AS pt_id, pt.code AS pt_code, pt.name AS pt_name,"
    " i.id AS ins_id, i.name AS ins_name FROM template_submissions s"
    " JOIN templates t ON t.id = s.template_id JOIN checklist_items ci ON ci.id = t.checklist_item_id"
    " JOIN policy_types pt ON pt.id = ci.policy_type_id LEFT JOIN insurers i ON i.id = t.insurer_id"
    " JOIN documents d ON d.id = s.document_id"
)


async def queue(
    rc: RequestContext, blob: BlobStore, limit: int, cursor: str | None, status: str
) -> QueuePage:
    _platform(rc)
    rows = (
        await rc.session.execute(
            text(
                _Q
                + " WHERE s.deleted_at IS NULL AND s.status = :st"  # nosec B608
                + _PAGE.format(c="s")
            ),
            {"st": status, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    evaluated = await asyncio.gather(
        *(
            _evaluate(blob, content.extension(r.doc_name), r.scan_status, r.s3_key)
            if r.status == "pending"
            else _none()
            for r in page.items
        )
    )
    items = []
    for r, checks in zip(page.items, evaluated, strict=True):
        pt, ins = _refs(r)
        items.append(
            QueueItem(
                id=r.id,
                template_id=r.template_id,
                document_name=r.document_name,
                policy_type=pt,
                insurer=ins,
                status=r.status,
                submitted_at=r.created_at,
                file_kind=content.extension(r.doc_name),
                size_bytes=r.size_bytes,
                checks=checks,
            )
        )
    return QueuePage(items=items, next_cursor=page.next_cursor)


async def _none() -> ChecksOut | None:
    return None


async def _pending(rc: RequestContext, submission_id: UUID) -> object:
    row = (
        await rc.session.execute(
            text(_Q + " WHERE s.id = :i AND s.deleted_at IS NULL FOR UPDATE OF s"),  # nosec B608
            {"i": submission_id},
        )
    ).first()
    if row is None:
        raise not_found()
    if row.status != "pending":
        raise Problem(409, "already_reviewed", "This version has already been reviewed.")
    return row


async def review_download(rc: RequestContext, blob: BlobStore, submission_id: UUID) -> TemplateDownload:
    _platform(rc)
    row = (
        await rc.session.execute(
            text(
                "SELECT d.s3_key, d.mime, d.file_name FROM template_submissions s JOIN documents d"
                " ON d.id = s.document_id WHERE s.id = :i AND s.deleted_at IS NULL"
            ),
            {"i": submission_id},
        )
    ).first()
    if row is None:
        raise not_found()
    url = await blob.presign_get(
        row.s3_key, file_name=f"review.{content.extension(row.file_name)}", content_type=row.mime,
        expires=REVIEW_DOWNLOAD_SECONDS,
    )  # fmt: skip
    await rc.audit("template_submissions.review_download", "template_submissions", submission_id)
    return TemplateDownload(
        url=url, file_name=f"review.{content.extension(row.file_name)}", expires_in=REVIEW_DOWNLOAD_SECONDS
    )


async def approve(
    rc: RequestContext, blob: BlobStore, jobs: JobSender, submission_id: UUID, acknowledged: bool
) -> ReviewOut:
    _platform(rc)
    row = await _pending(rc, submission_id)
    ext = content.extension(row.doc_name)  # type: ignore[attr-defined]
    checks = await _evaluate(blob, ext, row.scan_status, row.s3_key)  # type: ignore[attr-defined]
    if not checks.approvable:
        raise Problem(409, "not_approvable", "Only a clean file of the right type can be approved.")
    if checks.needs_manual_check and not acknowledged:
        raise Problem(
            409, "manual_check_required", "The automated checks flagged this file. Confirm you checked it."
        )
    template_id: UUID = row.template_id  # type: ignore[attr-defined]
    doc = (
        await rc.session.execute(
            text(
                "SELECT d.s3_key, d.mime, d.size_bytes, d.sha256 FROM template_submissions s JOIN documents d"
                " ON d.id = s.document_id WHERE s.id = :i"
            ),
            {"i": submission_id},
        )
    ).one()
    version_no: int = (
        await rc.session.execute(
            text("SELECT coalesce(max(version_no), 0) + 1 FROM template_versions WHERE template_id = :t"),
            {"t": template_id},
        )
    ).scalar_one()
    new_key = f"shared/templates/{uuid4().hex}/template-v{version_no}.{ext}"
    await blob.copy(doc.s3_key, None, new_key)  # a failed commit leaves an unreferenced copy only
    version_id = uuid4()
    await rc.session.execute(
        text(
            "UPDATE template_versions SET status = 'archived' WHERE template_id = :t AND status = 'approved'"
        ),
        {"t": template_id},
    )
    await rc.session.execute(
        text(
            "INSERT INTO template_versions (id, template_id, version_no, s3_key, file_name, mime, size_bytes,"
            " sha256, scan_status, status, reviewed_by, reviewed_at) VALUES (:i, :t, :n, :k, :f, :m, :s, :h,"
            " 'clean', 'approved', :u, now())"
        ),
        {
            "i": version_id, "t": template_id, "n": version_no, "k": new_key,
            "f": f"template-v{version_no}.{ext}", "m": doc.mime, "s": doc.size_bytes, "h": doc.sha256,
            "u": rc.principal.user_id,
        },
    )  # fmt: skip
    await rc.session.execute(
        text("UPDATE templates SET current_version_id = :v WHERE id = :t"),
        {"v": version_id, "t": template_id},
    )
    await rc.session.execute(
        text(
            "UPDATE template_submissions SET status = 'approved', reviewed_by = :u, reviewed_at = now(),"
            " published_version_id = :v WHERE id = :i"
        ),
        {"u": rc.principal.user_id, "v": version_id, "i": submission_id},
    )
    await rc.audit(  # platform scope only: no company on the row, so no company can read it
        "template_versions.approve", "template_versions", version_id,
        after={"template_id": str(template_id), "version_no": version_no},
    )  # fmt: skip
    request_id = rc.ctx.request_id

    async def notify() -> None:
        await jobs.send(NOTIFY_JOB, version_id, request_id)

    rc.after_commit.append(notify)
    return ReviewOut(id=submission_id, status="approved", version_no=version_no)


async def reject(rc: RequestContext, submission_id: UUID, note: str) -> ReviewOut:
    _platform(rc)
    await _pending(rc, submission_id)
    await rc.session.execute(
        text(
            "UPDATE template_submissions SET status = 'rejected', review_note = :n, reviewed_by = :u,"
            " reviewed_at = now() WHERE id = :i"
        ),
        {"n": note, "u": rc.principal.user_id, "i": submission_id},
    )
    await rc.audit("template_submissions.reject", "template_submissions", submission_id)
    return ReviewOut(id=submission_id, status="rejected", version_no=None)
