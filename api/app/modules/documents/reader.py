"""FileReader for the ERP upload service (D-027): the file is a company-owned document.

It reads the document row under the caller's own RLS context (another company's id is a 404), serves clean
files only, and refuses anything over the size bound before the bytes are fetched."""

from uuid import UUID

from sqlalchemy import text

from app.core.errors import Problem
from app.core.session import RequestContext
from app.core.storage import Storage
from app.modules.common import not_found
from app.modules.erp.files import StoredFile


class DocumentFileReader:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    async def read(self, rc: RequestContext, document_id: UUID, *, max_bytes: int) -> StoredFile:
        row = (
            await rc.session.execute(
                text(
                    "SELECT s3_key, file_name, size_bytes, scan_status FROM documents"
                    " WHERE id = :i AND owner_type IN ('company', 'sync_run') AND deleted_at IS NULL"
                ),
                {"i": document_id},
            )
        ).first()
        if row is None:
            raise not_found()
        if row.scan_status == "pending":
            raise Problem(409, "scan_pending", "The file is still being checked.")
        if row.scan_status != "clean":
            raise Problem(410, "file_unavailable", "This file is not available.")
        if row.size_bytes > max_bytes:
            raise Problem(413, "file_too_large", "The file is larger than this upload accepts.")
        try:
            data = await self._storage.read(row.s3_key, None, limit=max_bytes)
        except ValueError as exc:
            raise Problem(413, "file_too_large", "The file is larger than this upload accepts.") from exc
        return StoredFile(data, row.file_name)
