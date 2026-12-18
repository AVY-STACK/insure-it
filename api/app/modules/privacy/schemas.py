from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.common import Strict

RecordType = Literal[
    "users", "claim_contacts", "policies", "incidents", "claims", "documents", "email_messages",
    "consent_records",
]  # fmt: skip


class NoticeOut(BaseModel):
    id: UUID
    purpose: str
    version: int
    text: str
    effective_from: date | None
    published: bool


class NoticeCreate(Strict):
    purpose: str = Field(pattern=r"^[a-z_]{1,64}$")
    text: str = Field(min_length=1, max_length=20000)


class NoticeUpdate(Strict):
    text: str = Field(min_length=1, max_length=20000)


class NoticeList(BaseModel):
    items: list[NoticeOut]


class ConsentOut(BaseModel):
    id: UUID
    purpose: str
    notice_version: int
    given_at: datetime
    given_by: UUID
    withdrawn_at: datetime | None
    withdrawn_by: UUID | None
    withdrawal_reason: str | None


class ConsentList(BaseModel):
    items: list[ConsentOut]


class GiveConsent(Strict):
    purpose: str = Field(pattern=r"^[a-z_]{1,64}$")
    notice_version: int = Field(ge=1)


class WithdrawIn(Strict):
    purpose: str = Field(pattern=r"^[a-z_]{1,64}$")
    reason: str | None = Field(None, max_length=500)


class WithdrawOut(BaseModel):
    anonymised: bool
    deferred: bool = False


class RetentionRuleOut(BaseModel):
    record_type: RecordType
    years: int | None
    end_action: Literal["anonymise", "delete"] | None


class RetentionRuleSet(Strict):
    years: int = Field(ge=1, le=100)
    end_action: Literal["anonymise", "delete"]


class RetentionList(BaseModel):
    items: list[RetentionRuleOut]
    unset_count: int
