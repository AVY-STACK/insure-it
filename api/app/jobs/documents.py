"""scan_document: quarantine file to tenant key, or delete (threat F-1 to F-8, W-1, W-7)."""

import hashlib
import logging
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit
from app.core.context import TenantContext
from app.core.db import tenant_session
from app.core.queue import Message
from app.core.scanner import ScannerUnavailable
from app.jobs.worker import MAX_RECEIVES, Retry, Services, job
from app.modules.documents import content

log = logging.getLogger("app.jobs.documents")


async def _scope(doc_id: UUID) -> tuple[UUID, UUID] | None:
    """The tenant comes from the database through a narrow definer function, never from the message."""
    async with tenant_session(TenantContext(user_id=None, tier=None), worker=True) as s:
        row = (await s.execute(text("SELECT * FROM fn_document_scope(:i)"), {"i": doc_id})).first()
    return None if row is None else (row.group_id, row.company_id)


@job("scan_document")
async def scan_document(msg: Message, svc: Services) -> None:
    scope = await _scope(msg.record_id)
    if scope is None:
        return  # the row is gone: nothing to do
    group_id, company_id = scope
    ctx = TenantContext(
        user_id=None, tier="company", group_id=group_id, company_id=company_id,
        request_id=msg.request_id or uuid4(),
    )  # fmt: skip
    async with tenant_session(ctx, worker=True) as s:
        doc = (
            await s.execute(
                text(
                    "SELECT s3_key, file_name, size_bytes, sha256, scan_status, deleted_at FROM documents"
                    " WHERE id = :i FOR UPDATE"
                ),
                {"i": msg.record_id},
            )
        ).first()
        if doc is None or doc.deleted_at is not None or doc.scan_status != "pending":
            return  # duplicate delivery or already decided
        ext = content.extension(doc.file_name)
        info = await svc.storage.head(doc.s3_key)
        if info is None:
            if msg.receive_count >= MAX_RECEIVES:
                await _reject(s, ctx, svc, msg.record_id, doc.s3_key, "upload_missing")
                return
            raise Retry(30)
        if info.size != doc.size_bytes or ext not in content.TYPES or info.size > content.size_limit(ext):
            await _reject(s, ctx, svc, msg.record_id, doc.s3_key, "size_mismatch")
            return
        # F-2: everything below works on this exact version, so a swap after the scan changes nothing.
        data = await svc.storage.read(doc.s3_key, info.version_id)
        digest = hashlib.sha256(data).digest()
        if bytes(doc.sha256) != digest:
            await _reject(s, ctx, svc, msg.record_id, doc.s3_key, "checksum_mismatch")
            return
        try:
            content.check_content(ext, data)
        except content.Rejected as exc:
            await _reject(s, ctx, svc, msg.record_id, doc.s3_key, exc.reason)
            return
        try:
            infected = await svc.scanner.scan(data)
        except ScannerUnavailable as exc:
            raise Retry(60) from exc  # F-5: stays pending; never treated as clean
        if infected:
            removed = await svc.storage.delete_all_versions(doc.s3_key)
            await s.execute(
                text("UPDATE documents SET scan_status = 'infected' WHERE id = :i"), {"i": msg.record_id}
            )
            await write_audit(
                s, ctx, action="job.documents.infected", entity_type="documents", entity_id=msg.record_id,
                after={"versions_removed": removed}, company_id=company_id, group_id=group_id,
            )  # fmt: skip
            return
        clean_key = doc.s3_key.removeprefix("quarantine/")
        await svc.storage.copy(doc.s3_key, info.version_id, clean_key)
        await s.execute(
            text("UPDATE documents SET s3_key = :k, sha256 = :h, scan_status = 'clean' WHERE id = :i"),
            {"k": clean_key, "h": digest, "i": msg.record_id},
        )
        await write_audit(
            s, ctx, action="job.documents.clean", entity_type="documents", entity_id=msg.record_id,
            company_id=company_id, group_id=group_id,
        )  # fmt: skip
    await svc.storage.delete_all_versions(doc.s3_key)  # after the commit: a retry still finds the source


async def _reject(
    s: AsyncSession, ctx: TenantContext, svc: Services, doc_id: UUID, key: str, reason: str
) -> None:
    """The file is not what it claims to be (or never arrived): delete the object, mark the row rejected,
    audit
    the reason code. The row stays listed so the person can see that it was refused."""
    removed = await svc.storage.delete_all_versions(key)
    await s.execute(text("UPDATE documents SET scan_status = 'rejected' WHERE id = :i"), {"i": doc_id})
    await write_audit(
        s, ctx, action="job.documents.rejected", entity_type="documents", entity_id=doc_id,
        after={"reason": reason, "versions_removed": removed},
        company_id=ctx.company_id, group_id=ctx.group_id,
    )  # fmt: skip
