from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field

from app.modules.common import Strict

IncidentType = Literal["fire", "water", "theft", "collapse", "other"]
IncidentStatus = Literal["reported", "under_review", "claim_opened", "closed_no_claim"]


class IncidentIn(Strict):
    plant_id: UUID
    storage_location_id: UUID | None = None
    occurred_at: AwareDatetime
    type: IncidentType
    description: str = Field(min_length=1, max_length=4000)


class CloseIn(Strict):
    reason: str = Field(min_length=1, max_length=1000)


class IncidentOut(BaseModel):
    id: UUID
    incident_no: str
    plant_id: UUID
    storage_location_id: UUID | None
    occurred_at: datetime
    type: IncidentType
    status: IncidentStatus
    close_reason: str | None
    reported_by: UUID | None
    created_at: datetime
    photo_count: int
    intimation_due_at: datetime | None  # the earliest deadline among the suggested policies


class IncidentPage(BaseModel):
    items: list[IncidentOut]
    next_cursor: str | None = None


class PhotoOut(BaseModel):
    document_id: UUID
    file_name: str
    scan_status: str


class PolicyLink(BaseModel):
    policy_id: UUID
    policy_no: str
    source: Literal["suggested", "confirmed"]
    intimation_due_at: datetime | None


class DeadlineOut(BaseModel):
    policy_id: UUID
    type: Literal["intimation", "documents", "survey"]
    due_at: datetime
    met_at: datetime | None


class SnapshotOut(BaseModel):
    id: UUID
    feed: Literal["assets", "inventory"]
    as_on_date: date | None
    no_data: bool
    data: dict[str, object] | None
    fresh_upload_requested: bool
    fresh_upload_received_at: datetime | None
    created_at: datetime


class IncidentDetail(IncidentOut):
    description: str
    photos: list[PhotoOut]
    policies: list[PolicyLink]
    deadlines: list[DeadlineOut]
    snapshots: list[SnapshotOut]
