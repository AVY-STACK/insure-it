"""Plants, users, sign-in, roles and notifications (migration 0002)."""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, FetchedValue, ForeignKey, Text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.core.context import Tier
from app.models.base import Base, Record, TenantRecord, secret
from app.models.enums import InvitePurpose, SubscriptionStatus, UserPreferenceTheme, UserStatus


class User(Record):
    __tablename__ = "users"

    tier: Mapped[Tier] = mapped_column(Text)
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("groups.id"))
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("companies.id"))
    is_admin: Mapped[bool] = mapped_column(server_default=FetchedValue())
    name_enc: Mapped[bytes]
    email_enc: Mapped[bytes | None]
    email_hmac: Mapped[bytes | None]
    phone_enc: Mapped[bytes | None]
    password_hash: Mapped[str | None] = secret()
    totp_secret_enc: Mapped[bytes | None] = secret()
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    mfa_enabled: Mapped[bool] = mapped_column(server_default=FetchedValue())
    status: Mapped[UserStatus] = mapped_column(Text, server_default=FetchedValue())
    first_signin_at: Mapped[datetime | None]
    password_changed_at: Mapped[datetime | None]


class RecoveryCode(Record):
    __tablename__ = "recovery_codes"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    code_hash: Mapped[bytes] = secret()
    used_at: Mapped[datetime | None]


class RefreshToken(Record):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    family_id: Mapped[UUID]
    token_hash: Mapped[bytes] = secret()
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class Invite(Record):
    __tablename__ = "invites"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[InvitePurpose] = mapped_column(Text, server_default=FetchedValue())
    token_hash: Mapped[bytes] = secret()
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class FailedSignin(Base):
    __tablename__ = "failed_signins"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
    tier: Mapped[Tier] = mapped_column(Text)
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("groups.id"))
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("companies.id"))
    email_hmac: Mapped[bytes]
    ip: Mapped[str | None] = mapped_column(INET)


class Notification(Record):
    __tablename__ = "notifications"
    # The writer may not be allowed to read the row back, so nothing is fetched after an insert.
    __mapper_args__ = {"eager_defaults": False}

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str]
    title: Mapped[str]
    body: Mapped[str] = mapped_column(server_default=FetchedValue())
    link: Mapped[str | None]
    read_at: Mapped[datetime | None]


class UserPreference(Record):
    __tablename__ = "user_preferences"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    theme: Mapped[UserPreferenceTheme] = mapped_column(Text, server_default=FetchedValue())
    email_notifications: Mapped[bool] = mapped_column(server_default=FetchedValue())


class Plant(TenantRecord):
    __tablename__ = "plants"

    erp_plant_code: Mapped[str]
    name: Mapped[str]
    address: Mapped[str | None]
    plant_head_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class StorageLocation(TenantRecord):
    __tablename__ = "storage_locations"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"))
    erp_code: Mapped[str]
    name: Mapped[str]


class Permission(Record):
    __tablename__ = "permissions"

    code: Mapped[str]
    description: Mapped[str]


class Role(TenantRecord):
    __tablename__ = "roles"

    name: Mapped[str]
    plant_scoped: Mapped[bool] = mapped_column(server_default=FetchedValue())


class RolePermission(TenantRecord):
    __tablename__ = "role_permissions"

    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id"))
    permission_code: Mapped[str] = mapped_column(ForeignKey("permissions.code"))


class UserRole(TenantRecord):
    __tablename__ = "user_roles"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id"))


class UserPlant(TenantRecord):
    __tablename__ = "user_plants"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class AllowedEmailDomain(TenantRecord):
    __tablename__ = "allowed_email_domains"

    domain: Mapped[str]


class Subscription(TenantRecord):
    __tablename__ = "subscriptions"

    status: Mapped[SubscriptionStatus] = mapped_column(Text, server_default=FetchedValue())
    starts_on: Mapped[date | None]
    ends_on: Mapped[date | None]
    requested_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
