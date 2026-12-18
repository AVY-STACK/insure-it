"""Documents and the template library (migration 0006)."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import BigInteger, FetchedValue, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Record, TenantRecord
from app.models.enums import (
    DocumentOwnerType,
    DocumentSource,
    ScanStatus,
    TemplateSubmissionStatus,
    TemplateVersionStatus,
)


class Document(TenantRecord):
    __tablename__ = "documents"

    plant_id: Mapped[UUID | None] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    owner_type: Mapped[DocumentOwnerType] = mapped_column(Text)
    owner_id: Mapped[UUID]
    category_id: Mapped[UUID | None] = mapped_column(ForeignKey("document_categories.id"))
    s3_key: Mapped[str]
    file_name: Mapped[str]
    mime: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[bytes | None]
    scan_status: Mapped[ScanStatus] = mapped_column(Text, server_default=FetchedValue())
    source: Mapped[DocumentSource] = mapped_column(Text, server_default=FetchedValue())
    version: Mapped[int] = mapped_column(server_default=FetchedValue())
    replaces_document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id"))
    expiry_date: Mapped[date | None]
    uploaded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class Template(Record):
    __tablename__ = "templates"

    checklist_item_id: Mapped[UUID] = mapped_column(ForeignKey("checklist_items.id"))
    insurer_id: Mapped[UUID | None] = mapped_column(ForeignKey("insurers.id"))
    current_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("template_versions.id"))


class TemplateVersion(Record):
    __tablename__ = "template_versions"

    template_id: Mapped[UUID] = mapped_column(ForeignKey("templates.id"))
    version_no: Mapped[int]
    s3_key: Mapped[str]
    file_name: Mapped[str]
    mime: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[bytes | None]
    scan_status: Mapped[ScanStatus] = mapped_column(Text, server_default=FetchedValue())
    status: Mapped[TemplateVersionStatus] = mapped_column(Text, server_default=FetchedValue())
    review_note: Mapped[str | None]
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]


class TemplateSubmission(TenantRecord):
    __tablename__ = "template_submissions"

    template_id: Mapped[UUID] = mapped_column(ForeignKey("templates.id"))
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id"))
    status: Mapped[TemplateSubmissionStatus] = mapped_column(Text, server_default=FetchedValue())
    review_note: Mapped[str | None]
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    published_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("template_versions.id"))


class CompanyChecklistOverride(TenantRecord):
    __tablename__ = "company_checklist_overrides"

    policy_id: Mapped[UUID] = mapped_column(ForeignKey("policies.id"))
    checklist_item_id: Mapped[UUID] = mapped_column(ForeignKey("checklist_items.id"))
    required: Mapped[bool]
    note: Mapped[str | None]
