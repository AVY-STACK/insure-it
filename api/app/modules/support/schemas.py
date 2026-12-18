from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.common import Strict


class GrantCreate(Strict):
    scope: Literal["group", "company"]
    company_id: UUID | None = None
    mode: Literal["read_only", "read_write"]
    ends_at: datetime
    reason: str = Field(min_length=1, max_length=500)


class GrantOut(BaseModel):
    id: UUID
    scope: Literal["group", "company"]
    group_id: UUID
    company_id: UUID | None
    mode: Literal["read_only", "read_write"]
    starts_at: datetime
    ends_at: datetime
    reason: str
    granted_by: UUID
    revoked_at: datetime | None
    active: bool


class GrantPage(BaseModel):
    items: list[GrantOut]
    next_cursor: str | None = None
