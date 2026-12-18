"""Reminders, generated PDFs and consent (migration 0009)."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import FetchedValue, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.context import Tier
from app.models.base import Record, TenantRecord
from app.models.enums import (
    ConsentRecordPersonType,
    ConsentRecordRecordType,
    GeneratedPdfEntityType,
    GeneratedPdfType,
    ReminderChannel,
    ReminderTargetType,
    ReminderType,
)


class Reminder(TenantRecord):
    __tablename__ = "reminders"

    plant_id: Mapped[UUID | None] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    type: Mapped[ReminderType] = mapped_column(Text)
    target_type: Mapped[ReminderTargetType] = mapped_column(Text)
    target_id: Mapped[UUID]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    due_date: Mapped[date]
    lead_days: Mapped[int | None]
    channel: Mapped[ReminderChannel] = mapped_column(Text)
    sent_at: Mapped[datetime | None]
    done_at: Mapped[datetime | None]


class GeneratedPdf(TenantRecord):
    __tablename__ = "generated_pdfs"

    plant_id: Mapped[UUID | None] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    type: Mapped[GeneratedPdfType] = mapped_column(Text)
    entity_type: Mapped[GeneratedPdfEntityType] = mapped_column(Text)
    entity_id: Mapped[UUID]
    filters: Mapped[dict[str, object]] = mapped_column(JSONB, server_default=FetchedValue())
    generated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id"))


class ConsentRecord(Record):
    __tablename__ = "consent_records"

    tier: Mapped[Tier] = mapped_column(Text)
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("groups.id"))
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("companies.id"))
    person_type: Mapped[ConsentRecordPersonType] = mapped_column(Text)
    person_id: Mapped[UUID]
    purpose: Mapped[str]
    notice_version: Mapped[int]
    given_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    given_at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
    record_type: Mapped[ConsentRecordRecordType] = mapped_column(Text)
    record_id: Mapped[UUID]
    withdrawn_at: Mapped[datetime | None]
    withdrawn_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    withdrawal_reason: Mapped[str | None]
