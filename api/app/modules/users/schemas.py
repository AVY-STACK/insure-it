from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.core.context import Tier
from app.modules.common import ConsentIn, Strict

PermissionCode = Literal[
    "policies.view", "policies.edit", "premiums.record", "documents.upload", "incidents.report",
    "incidents.review", "claims.work", "claims.email", "claims.approve_submission",
    "claims.confirm_settlement", "data.upload", "reports.view",
]  # fmt: skip
Phone = Field(None, pattern=r"^\+?[0-9 ()-]{7,20}$")


class RoleRef(BaseModel):
    id: UUID
    name: str


class UserOut(BaseModel):
    id: UUID
    tier: Tier
    name: str
    email: str | None
    phone: str | None
    is_admin: bool
    status: Literal["invited", "active", "inactive", "anonymised"]
    first_signin_at: datetime | None
    created_at: datetime
    deleted_at: datetime | None
    roles: list[RoleRef]
    plant_ids: list[UUID]


class UserPage(BaseModel):
    items: list[UserOut]
    next_cursor: str | None = None


class UserCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Phone
    is_admin: bool = False
    role_ids: list[UUID] = Field(default_factory=list, max_length=20)
    plant_ids: list[UUID] = Field(default_factory=list, max_length=500)
    consent: ConsentIn | None = None


class UserUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Phone
    is_admin: bool | None = None
    consent: ConsentIn | None = None
    totp_code: str | None = Field(None, pattern=r"^[0-9]{6}$")


class IdList(Strict):
    ids: list[UUID] = Field(max_length=500)


class RoleIn(Strict):
    name: str = Field(min_length=1, max_length=80)
    plant_scoped: bool = False
    permissions: list[PermissionCode] = Field(max_length=12)


class RoleUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=80)
    plant_scoped: bool | None = None
    permissions: list[PermissionCode] | None = Field(None, max_length=12)


class RoleOut(BaseModel):
    id: UUID
    name: str
    plant_scoped: bool
    permissions: list[str]


class RoleList(BaseModel):
    items: list[RoleOut]


class PermissionOut(BaseModel):
    code: str
    description: str


class PermissionList(BaseModel):
    items: list[PermissionOut]
