from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AuditOut(BaseModel):
    id: UUID
    at: datetime
    actor_id: UUID | None
    actor_tier: str | None
    support_session: bool
    group_id: UUID | None
    company_id: UUID | None
    action: str
    entity_type: str
    entity_id: UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_cursor: str | None = None
