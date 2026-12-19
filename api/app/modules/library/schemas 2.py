from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.modules.common import Strict

Feed = Literal["org", "assets", "inventory"]
ClaimStage = Literal[
    "reported", "insurer_notified", "survey", "documents", "assessment", "settlement", "closed"
]
Attached = Literal["policy", "claim", "company"]


class PolicyTypeIn(Strict):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,31}$")
    name: str = Field(min_length=1, max_length=120)
    erp_feeds: list[Feed] = Field(default_factory=list, max_length=3)  # none: a register-only type


class PolicyTypeUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=120)
    erp_feeds: list[Feed] | None = Field(None, max_length=3)


class PolicyTypeOut(BaseModel):
    id: UUID
    code: str
    name: str
    erp_feeds: list[str]
    register_only: bool


class InsurerIn(Strict):
    name: str = Field(min_length=1, max_length=200)
    irdai_reg_no: str | None = Field(None, max_length=60)
    default_claims_email: EmailStr | None = None


class InsurerUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=200)
    irdai_reg_no: str | None = Field(None, max_length=60)
    default_claims_email: EmailStr | None = None


class InsurerOut(BaseModel):
    id: UUID
    name: str
    irdai_reg_no: str | None
    default_claims_email: str | None


class TimelineIn(Strict):
    intimation_days: int = Field(gt=0, le=365)
    document_days: int = Field(gt=0, le=365)
    survey_days: int = Field(gt=0, le=365)


class TimelineOut(TimelineIn):
    id: UUID
    policy_type_id: UUID
    insurer_id: UUID


class CategoryIn(Strict):
    attached_to: Attached
    name: str = Field(min_length=1, max_length=120)
    tracks_expiry: bool = False


class CategoryUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=120)
    tracks_expiry: bool | None = None


class CategoryRow(BaseModel):
    id: UUID
    attached_to: Attached
    name: str
    tracks_expiry: bool


class ChecklistIn(Strict):
    policy_type_id: UUID
    insurer_id: UUID | None = None  # none: applies to every insurer
    document_name: str = Field(min_length=1, max_length=200)
    mandatory: bool = True
    claim_stage: ClaimStage


class ChecklistUpdate(Strict):
    document_name: str | None = Field(None, min_length=1, max_length=200)
    mandatory: bool | None = None
    claim_stage: ClaimStage | None = None


class ChecklistOut(BaseModel):
    id: UUID
    policy_type_id: UUID
    insurer_id: UUID | None
    document_name: str
    mandatory: bool
    claim_stage: ClaimStage


class LetterTemplateOut(BaseModel):
    id: UUID
    type: str
    version: int
    created_at: datetime


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None
