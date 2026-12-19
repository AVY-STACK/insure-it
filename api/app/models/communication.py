"""Claim email and secure links (migration 0008)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import FetchedValue, ForeignKey, SmallInteger, Text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantRecord, secret
from app.models.enums import (
    EmailConnectionStatus,
    EmailMessageDirection,
    EmailMessageStatus,
    LinkAccessLogEvent,
    MailProvider,
    SecureLinkPurpose,
)


class EmailConnection(TenantRecord):
    __tablename__ = "email_connections"

    provider: Mapped[MailProvider] = mapped_column(Text, server_default=FetchedValue())
    sending_address: Mapped[str | None]
    secret_ref: Mapped[str | None]
    status: Mapped[EmailConnectionStatus] = mapped_column(Text, server_default=FetchedValue())
    connected_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    connected_at: Mapped[datetime | None]


class EmailMessage(TenantRecord):
    __tablename__ = "email_messages"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    query_id: Mapped[UUID | None] = mapped_column(ForeignKey("queries.id"))
    direction: Mapped[EmailMessageDirection] = mapped_column(Text)
    provider: Mapped[MailProvider] = mapped_column(Text)
    from_enc: Mapped[bytes]
    to_enc: Mapped[bytes]
    cc_enc: Mapped[bytes | None]
    subject_enc: Mapped[bytes | None]
    body_s3_key: Mapped[str | None]
    message_id: Mapped[str | None]
    in_reply_to: Mapped[str | None]
    sent_at: Mapped[datetime | None]
    received_at: Mapped[datetime | None]
    status: Mapped[EmailMessageStatus] = mapped_column(Text)


class EmailAttachment(TenantRecord):
    __tablename__ = "email_attachments"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    email_message_id: Mapped[UUID] = mapped_column(ForeignKey("email_messages.id"))
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id"))


class SecureLink(TenantRecord):
    __tablename__ = "secure_links"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("claims.id"))
    token_hash: Mapped[bytes] = secret()
    purpose: Mapped[SecureLinkPurpose] = mapped_column(Text)
    recipient_email_enc: Mapped[bytes]
    expires_at: Mapped[datetime]
    otp_hash: Mapped[bytes | None] = secret()
    otp_expires_at: Mapped[datetime | None]
    otp_sends: Mapped[int] = mapped_column(SmallInteger, server_default=FetchedValue())
    otp_attempts: Mapped[int] = mapped_column(SmallInteger, server_default=FetchedValue())
    revoked_at: Mapped[datetime | None]


class SecureLinkDocument(TenantRecord):
    __tablename__ = "secure_link_documents"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    secure_link_id: Mapped[UUID] = mapped_column(ForeignKey("secure_links.id"))
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id"))


class LinkAccessLog(TenantRecord):
    __tablename__ = "link_access_log"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"), server_default=FetchedValue())
    secure_link_id: Mapped[UUID] = mapped_column(ForeignKey("secure_links.id"))
    document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id"))
    ip: Mapped[str | None] = mapped_column(INET)
    event: Mapped[LinkAccessLogEvent] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
