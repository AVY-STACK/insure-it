from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, EmailStr, Field

from app.modules.common import ConsentIn, Strict

Alias = Field(pattern=r"^[A-Z0-9]{1,10}$")
Phone = Field(None, pattern=r"^\+?[0-9 ()-]{7,20}$")
Domain = Field(pattern=r"^([a-z0-9]([a-z0-9-]*[a-z0-9])?[.])+[a-z]{2,}$", max_length=253)


class FirstAdmin(Strict):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Phone


class GroupCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    alias: str = Alias
    admin: FirstAdmin
    consent: ConsentIn | None = None


class GroupUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=200)
    status: Literal["active", "inactive"] | None = None


class GroupOut(BaseModel):
    id: UUID
    name: str
    alias: str
    status: Literal["active", "inactive"]
    created_at: datetime


class GroupPage(BaseModel):
    items: list[GroupOut]
    next_cursor: str | None = None


class CompanyCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    alias: str = Alias
    erp_type: str | None = Field(None, max_length=60)
    allowed_domains: list[str] = Field(min_length=1, max_length=50)
    admin: FirstAdmin
    consent: ConsentIn | None = None


class CompanyUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=200)
    erp_type: str | None = Field(None, max_length=60)


class PauseIn(Strict):
    reason: str = Field(min_length=1, max_length=500)


class CompanyOut(BaseModel):
    id: UUID
    group_id: UUID
    name: str
    alias: str
    erp_type: str | None
    paused: bool
    pause_reason: str | None
    paused_at: datetime | None
    created_at: datetime


class CompanyPage(BaseModel):
    items: list[CompanyOut]
    next_cursor: str | None = None


class CompanyOption(BaseModel):
    id: UUID
    name: str
    alias: str


class CompanyOptions(BaseModel):
    items: list[CompanyOption]
    next_cursor: str | None = None


class SubscriptionOut(BaseModel):
    id: UUID
    group_id: UUID
    company_id: UUID
    company_name: str
    status: Literal["requested", "active", "ended"]
    starts_on: date | None
    ends_on: date | None
    created_at: datetime


class SubscriptionPage(BaseModel):
    items: list[SubscriptionOut]
    next_cursor: str | None = None


class ActivateIn(Strict):
    starts_on: date
    ends_on: date | None = None


class PlantIn(Strict):
    erp_plant_code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    address: str | None = Field(None, max_length=500)


class PlantUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=200)
    address: str | None = Field(None, max_length=500)


class PlantOut(BaseModel):
    id: UUID
    erp_plant_code: str
    name: str
    address: str | None
    created_at: datetime


class PlantPage(BaseModel):
    items: list[PlantOut]
    next_cursor: str | None = None


class StorageIn(Strict):
    erp_code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)


class StorageUpdate(Strict):
    name: str = Field(min_length=1, max_length=200)


class StorageOut(BaseModel):
    id: UUID
    plant_id: UUID
    erp_code: str
    name: str


class StorageList(BaseModel):
    items: list[StorageOut]


def _lower(v: object) -> object:
    return v.strip().lower() if isinstance(v, str) else v


class DomainIn(Strict):
    domain: Annotated[str, BeforeValidator(_lower)] = Domain


class DomainOut(BaseModel):
    id: UUID
    domain: str


class DomainList(BaseModel):
    items: list[DomainOut]


class PlatformOverview(BaseModel):
    groups_active: int
    groups_inactive: int
    companies: int
    subscriptions_requested: int
    subscriptions_ending_30_days: list[SubscriptionOut]
    active_support_grants: int
    retention_rules_unset: int
    notice_published: bool
