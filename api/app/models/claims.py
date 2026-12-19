"""Incidents and claims (migration 0007)."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import FetchedValue, ForeignKey, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantRecord
from app.models.enums import (
    ClaimCloseOutcome,
    ClaimContactRole,
    ClaimDeadlineType,
    ClaimSide,
    ClaimStage,
    Feed,
    IncidentPolicySource,
    IncidentStatus,
    IncidentType,
    QueryRaisedByParty,
    QueryStatus,
)


class Incident(TenantRecord):
    __tablename__ = "incidents"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"))
    incident_no: Mapped[str] = mapped_column(server_default=FetchedValue())
    storage_location_id: Mapped[UUID | None] = mapped_column(ForeignKey("storage_locations.id"))
    occurred_at: Mapped[datetime]
    type: Mapped[IncidentType] = mapped_column(Text)
    description_enc: Mapped[bytes]
    reported_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[IncidentStatus] = mapped_column(Text, server_default=FetchedValue())
    close_reason: Mapped[str | None]
    beam_ref: Mapped[str | None]


class IncidentPolicy(TenantRecord):
    __tablename__ = "incident_policies"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id"))
    policy_id: Mapped[UUID] = mapped_column(ForeignKey("policies.id"))
    source: Mapped[IncidentPolicySource] = mapped_column(Text, server_default=FetchedValue())


class IncidentSnapshot(TenantRecord):
    __tablename__ = "incident_snapshots"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id"))
    feed: Mapped[Feed] = mapped_column(Text)
    as_on_date: Mapped[date | None]
    source_sync_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("sync_runs.id"))
    data: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    fresh_upload_requested: Mapped[bool] = mapped_column(server_default=FetchedValue())
    fresh_upload_received_at: Mapped[datetime | None]


class Claim(TenantRecord):
    __tablename__ = "claims"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_no: Mapped[str] = mapped_column(server_default=FetchedValue())
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id"))
    policy_id: Mapped[UUID] = mapped_column(ForeignKey("policies.id"))
    insurer_claim_no: Mapped[str | None]
    email_token: Mapped[str] = mapped_column(server_default=FetchedValue())
    stage: Mapped[ClaimStage] = mapped_column(Text, server_default=FetchedValue())
    close_outcome: Mapped[ClaimCloseOutcome | None] = mapped_column(Text)
    side: Mapped[ClaimSide] = mapped_column(Text, server_default=FetchedValue())
    amount_claimed: Mapped[Decimal | None]
    amount_assessed: Mapped[Decimal | None]
    amount_settled: Mapped[Decimal | None]
    submission_prepared_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    submission_approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    submission_approved_at: Mapped[datetime | None]
    submission_pack_sha256: Mapped[bytes | None]
    query_count: Mapped[int] = mapped_column(server_default=FetchedValue())


class ClaimContact(TenantRecord):
    __tablename__ = "claim_contacts"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    role: Mapped[ClaimContactRole] = mapped_column(Text)
    name_enc: Mapped[bytes]
    email_enc: Mapped[bytes | None]
    phone_enc: Mapped[bytes | None]
    anonymised_at: Mapped[datetime | None]


class ClaimStatusHistory(TenantRecord):
    __tablename__ = "claim_status_history"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    from_stage: Mapped[ClaimStage | None] = mapped_column(Text)
    to_stage: Mapped[ClaimStage] = mapped_column(Text)
    changed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
    note: Mapped[str | None]


class ClaimDeadline(TenantRecord):
    __tablename__ = "claim_deadlines"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id"))
    policy_id: Mapped[UUID] = mapped_column(ForeignKey("policies.id"))
    claim_id: Mapped[UUID | None] = mapped_column(ForeignKey("claims.id"))
    type: Mapped[ClaimDeadlineType] = mapped_column(Text)
    due_at: Mapped[datetime]
    met_at: Mapped[datetime | None]
    reminder_level: Mapped[int] = mapped_column(SmallInteger, server_default=FetchedValue())


class ClaimDocument(TenantRecord):
    __tablename__ = "claim_documents"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    checklist_item_id: Mapped[UUID | None] = mapped_column(ForeignKey("checklist_items.id"))
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id"))
    version: Mapped[int] = mapped_column(server_default=FetchedValue())


class Query(TenantRecord):
    __tablename__ = "queries"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    query_no: Mapped[str] = mapped_column(server_default=FetchedValue())
    raised_by_party: Mapped[QueryRaisedByParty] = mapped_column(Text)
    raised_on: Mapped[date]
    description: Mapped[str]
    due_on: Mapped[date | None]
    owner_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[QueryStatus] = mapped_column(Text, server_default=FetchedValue())
    closed_on: Mapped[date | None]


class QueryDocument(TenantRecord):
    __tablename__ = "query_documents"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    query_id: Mapped[UUID] = mapped_column(ForeignKey("queries.id"))
    claim_document_id: Mapped[UUID] = mapped_column(ForeignKey("claim_documents.id"))


class Settlement(TenantRecord):
    __tablename__ = "settlements"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    amount: Mapped[Decimal]
    settled_on: Mapped[date]
    payment_ref: Mapped[str | None]
    confirmed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
