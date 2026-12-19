from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.common import Strict

OwnerType = Literal["policy", "claim", "company", "incident"]


class UploadRequest(Strict):
    owner_type: OwnerType
    owner_id: UUID
    category_id: UUID | None = None
    file_name: str = Field(min_length=1, max_length=200)
    mime: str = Field(min_length=3, max_length=120)
    size_bytes: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    expiry_date: date | None = None
    replaces_document_id: UUID | None = None


class SignedUpload(BaseModel):
    method: Literal["PUT"] = "PUT"
    url: str
    headers: dict[str, str]
    expires_in: int


class UploadStarted(BaseModel):
    document_id: UUID
    upload: SignedUpload


class DocumentOut(BaseModel):
    id: UUID
    owner_type: str
    owner_id: UUID
    category_id: UUID | None
    file_name: str
    mime: str
    size_bytes: int
    scan_status: Literal["pending", "clean", "infected", "rejected"]
    version: int
    replaces_document_id: UUID | None
    expiry_date: date | None
    uploaded_by: UUID | None
    created_at: datetime
    is_current: bool


class DocumentPage(BaseModel):
    items: list[DocumentOut]
    next_cursor: str | None = None


class VersionList(BaseModel):
    items: list[DocumentOut]


class DownloadUrl(BaseModel):
    url: str
    expires_at: datetime
    expires_in: int


class CategoryOut(BaseModel):
    id: UUID
    attached_to: Literal["policy", "claim", "company"]
    name: str
    tracks_expiry: bool


class CategoryList(BaseModel):
    items: list[CategoryOut]
