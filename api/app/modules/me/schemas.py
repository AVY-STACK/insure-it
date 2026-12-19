from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.context import Tier


class Scope(BaseModel):
    id: UUID
    name: str
    alias: str


class SupportSession(BaseModel):
    company_name: str
    mode: Literal["read_only", "read_write"]
    ends_at: datetime


class CurrentUser(BaseModel):
    id: UUID
    name: str
    tier: Tier
    is_admin: bool
    permissions: list[str]
    group: Scope | None
    company: Scope | None
    theme_preference: Literal["system", "light", "dark"]
    email_notifications: bool
    support_session: SupportSession | None


class PreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: Literal["system", "light", "dark"] | None = None
    email_notifications: bool | None = None


class Preferences(BaseModel):
    theme_preference: Literal["system", "light", "dark"]
    email_notifications: bool


class NotificationOut(BaseModel):
    id: UUID
    title: str
    body: str
    link: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    unread_count: int
    next_cursor: str | None = None


class NotificationQuery(BaseModel):
    limit: int = Field(20, ge=1, le=100)
    cursor: str | None = Field(None, max_length=256)
