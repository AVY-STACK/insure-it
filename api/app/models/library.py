"""Platform library, shared by all companies (migration 0003)."""

from datetime import date
from uuid import UUID

from sqlalchemy import FetchedValue, ForeignKey, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Record
from app.models.enums import (
    ClaimStage,
    DocumentCategoryAttachedTo,
    Feed,
    LetterTemplateType,
    RetentionRuleEndAction,
    RetentionRuleRecordType,
)


class PolicyType(Record):
    __tablename__ = "policy_types"

    code: Mapped[str]
    name: Mapped[str]
    erp_feeds: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=FetchedValue())
    register_only: Mapped[bool] = mapped_column(server_default=FetchedValue())


class Insurer(Record):
    __tablename__ = "insurers"

    name: Mapped[str]
    irdai_reg_no: Mapped[str | None]
    default_claims_email: Mapped[str | None]


class TimelineDefault(Record):
    __tablename__ = "timeline_defaults"

    policy_type_id: Mapped[UUID] = mapped_column(ForeignKey("policy_types.id"))
    insurer_id: Mapped[UUID] = mapped_column(ForeignKey("insurers.id"))
    intimation_days: Mapped[int]
    document_days: Mapped[int]
    survey_days: Mapped[int]


class DocumentCategory(Record):
    __tablename__ = "document_categories"

    attached_to: Mapped[DocumentCategoryAttachedTo] = mapped_column(Text)
    name: Mapped[str]
    tracks_expiry: Mapped[bool] = mapped_column(server_default=FetchedValue())


class ChecklistItem(Record):
    __tablename__ = "checklist_items"

    policy_type_id: Mapped[UUID] = mapped_column(ForeignKey("policy_types.id"))
    insurer_id: Mapped[UUID | None] = mapped_column(ForeignKey("insurers.id"))
    document_name: Mapped[str]
    mandatory: Mapped[bool] = mapped_column(server_default=FetchedValue())
    claim_stage: Mapped[ClaimStage] = mapped_column(Text)


class LetterTemplate(Record):
    __tablename__ = "letter_templates"

    type: Mapped[LetterTemplateType] = mapped_column(Text)
    version: Mapped[int]
    source: Mapped[str]


class UploadTemplate(Record):
    __tablename__ = "upload_templates"

    feed: Mapped[Feed] = mapped_column(Text)
    version: Mapped[int]
    columns: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    sample_s3_key: Mapped[str | None]


class ConsentNotice(Record):
    __tablename__ = "consent_notices"

    version: Mapped[int]
    purpose: Mapped[str]
    text: Mapped[str]
    effective_from: Mapped[date | None]


class RetentionRule(Record):
    __tablename__ = "retention_rules"

    record_type: Mapped[RetentionRuleRecordType] = mapped_column(Text)
    years: Mapped[int | None]
    end_action: Mapped[RetentionRuleEndAction | None] = mapped_column(Text)
