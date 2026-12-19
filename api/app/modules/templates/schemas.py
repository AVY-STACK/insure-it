from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.common import Strict

SubmissionStatus = Literal["pending", "approved", "rejected"]
Finding = Literal["email", "phone", "pan", "gstin", "author_metadata", "unscannable"]


class PolicyTypeRef(BaseModel):
    id: UUID
    code: str
    name: str


class InsurerRef(BaseModel):
    id: UUID
    name: str


class TemplateOut(BaseModel):
    """What every company sees. Nothing here says who submitted a version."""

    id: UUID
    document_name: str
    policy_type: PolicyTypeRef
    insurer: InsurerRef | None
    version_no: int | None
    file_name: str | None  # always the neutral name, template-v<n>.<ext>
    mime: str | None
    size_bytes: int | None
    approved_at: datetime | None


class TemplatePage(BaseModel):
    items: list[TemplateOut]
    next_cursor: str | None = None


class TemplateDownload(BaseModel):
    url: str
    file_name: str
    expires_in: int


class SubmissionIn(Strict):
    document_id: UUID


class SubmissionOut(BaseModel):
    id: UUID
    template_id: UUID
    document_name: str
    policy_type: PolicyTypeRef
    insurer: InsurerRef | None
    status: SubmissionStatus
    review_note: str | None
    created_at: datetime
    reviewed_at: datetime | None
    scan_status: str


class SubmissionPage(BaseModel):
    items: list[SubmissionOut]
    next_cursor: str | None = None


class TemplateSlotIn(Strict):
    checklist_item_id: UUID
    insurer_id: UUID | None = None


class ChecksOut(BaseModel):
    type_ok: bool
    scan_status: str
    findings: list[Finding]
    counts: dict[str, int]
    needs_manual_check: bool
    approvable: bool


class QueueItem(BaseModel):
    """Platform's review queue. It deliberately carries no company, group or uploader."""

    id: UUID
    template_id: UUID
    document_name: str
    policy_type: PolicyTypeRef
    insurer: InsurerRef | None
    status: SubmissionStatus
    submitted_at: datetime
    file_kind: str
    size_bytes: int
    checks: ChecksOut | None  # pending items only


class QueuePage(BaseModel):
    items: list[QueueItem]
    next_cursor: str | None = None


class ApproveIn(Strict):
    acknowledge_manual_check: bool = False


class RejectIn(Strict):
    note: str = Field(min_length=1, max_length=1000)


class ReviewOut(BaseModel):
    id: UUID
    status: SubmissionStatus
    version_no: int | None
