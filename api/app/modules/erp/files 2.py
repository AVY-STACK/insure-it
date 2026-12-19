"""How the ERP upload service receives file bytes.

The service never talks to S3 itself. The caller (the document pipeline) supplies a `FileReader`, which must

- find the document under the caller's own RLS context (another company's document is a 404),
- return it only when it is clean (scanned, not quarantined), and
- refuse anything larger than `max_bytes`.

Wiring left to do: an implementation over the documents table and `app.core.storage.Storage`, set as
`app.state.erp_files` when the application is created."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.core.session import RequestContext


@dataclass(frozen=True, slots=True)
class StoredFile:
    content: bytes
    file_name: str


class FileReader(Protocol):
    async def read(self, rc: RequestContext, document_id: UUID, *, max_bytes: int) -> StoredFile: ...
