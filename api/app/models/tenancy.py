"""Tenancy roots, support grants, audit log and data keys (migration 0001)."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import FetchedValue, ForeignKey, Text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.context import Tier
from app.models.base import Base, Record
from app.models.enums import GroupStatus, SupportGrantMode, SupportGrantScope


class Group(Record):
    __tablename__ = "groups"

    name: Mapped[str]
    alias: Mapped[str]
    status: Mapped[GroupStatus] = mapped_column(Text, server_default=FetchedValue())
    is_demo: Mapped[bool] = mapped_column(server_default=FetchedValue())


class Company(Record):
    __tablename__ = "companies"

    group_id: Mapped[UUID] = mapped_column(ForeignKey("groups.id"))
    name: Mapped[str]
    alias: Mapped[str]
    erp_type: Mapped[str | None]
    paused: Mapped[bool] = mapped_column(server_default=FetchedValue())
    pause_reason: Mapped[str | None]
    paused_by: Mapped[UUID | None]
    paused_at: Mapped[datetime | None]
    is_demo: Mapped[bool] = mapped_column(server_default=FetchedValue())
    logo_document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id"))


class SupportGrant(Record):
    __tablename__ = "support_grants"

    scope: Mapped[SupportGrantScope] = mapped_column(Text)
    group_id: Mapped[UUID] = mapped_column(ForeignKey("groups.id"))
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("companies.id"))
    mode: Mapped[SupportGrantMode] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
    ends_at: Mapped[datetime]
    reason: Mapped[str]
    granted_by: Mapped[UUID] = mapped_column(server_default=FetchedValue())
    revoked_at: Mapped[datetime | None] = mapped_column(server_onupdate=FetchedValue())
    revoked_by: Mapped[UUID | None] = mapped_column(server_onupdate=FetchedValue())


class AuditLog(Base):
    __tablename__ = "audit_log"
    # The writer may not be allowed to read the row back, so nothing is fetched after an insert.
    __mapper_args__ = {"eager_defaults": False}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
    actor_id: Mapped[UUID | None]
    actor_tier: Mapped[str | None]
    support_session: Mapped[bool] = mapped_column(server_default=FetchedValue())
    group_id: Mapped[UUID | None]
    company_id: Mapped[UUID | None]
    action: Mapped[str]
    entity_type: Mapped[str]
    entity_id: Mapped[UUID | None]
    before: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    ip: Mapped[str | None] = mapped_column(INET)
    request_id: Mapped[UUID | None]


class DataKey(Base):
    __tablename__ = "data_keys"

    scope_id: Mapped[UUID] = mapped_column(primary_key=True)
    scope: Mapped[Tier] = mapped_column(Text)
    wrapped_key: Mapped[bytes]
    created_at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
