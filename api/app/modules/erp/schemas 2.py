from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.common import Strict

FeedParam = Literal["org", "assets", "inventory"]
FeedStatusCode = Literal["synced", "stale", "no_data"]
RunStatus = Literal["validating", "rejected", "loaded"]
MAPPING_MAX = 60


def _check_mapping(value: dict[str, str]) -> dict[str, str]:
    if len(value) > MAPPING_MAX:
        raise ValueError("too many columns")
    for k, v in value.items():
        if not 1 <= len(k) <= 200 or not 1 <= len(v) <= 100:
            raise ValueError("column names must be 1 to 200 characters")
    return value


class FeedStatusOut(BaseModel):
    feed: FeedParam
    plant_id: UUID | None
    plant_code: str | None
    source: Literal["upload", "api"]
    status: FeedStatusCode
    label: str  # "Synced", "Stale · 40 days" or "No data"
    days_old: int | None
    as_on_date: date | None
    last_update: datetime | None
    records: int
    sync_run_id: UUID | None


class FeedStatusList(BaseModel):
    items: list[FeedStatusOut]


class MappingIn(Strict):
    mapping: dict[str, str]

    _v = field_validator("mapping")(_check_mapping)


class MappingOut(BaseModel):
    feed: FeedParam
    mapping: dict[str, str]  # source column -> portal field


class InspectIn(Strict):
    document_id: UUID


class InspectOut(BaseModel):
    file_name: str
    headers: list[str]
    rows: int
    portal_fields: list[str]
    required_fields: list[str]
    suggested_mapping: dict[str, str]
    template_version: int | None  # stamped version of the file, None for files that are not our template
    current_template_version: int


class UploadIn(Strict):
    document_id: UUID
    as_on_date: date
    mapping: dict[str, str] | None = None  # None: the saved mapping, then name matching
    plant_id: UUID | None = None  # plant scope of this upload; None = all plants
    validate_only: bool = False

    _v = field_validator("mapping")(lambda v: v if v is None else _check_mapping(v))


class RowErrorOut(BaseModel):
    row: int
    column: str | None
    code: str
    message: str
    value: str | None = None


class UploadResult(BaseModel):
    status: Literal["loaded", "rejected", "validated"]  # validated: validate_only, nothing recorded
    sync_run_id: UUID | None
    rows_total: int
    rows_loaded: int
    error_count: int
    errors: list[RowErrorOut] = Field(max_length=100)  # the first 100; the full list is the Excel report
    truncated: bool
    error_report_url: str | None


class SyncRunOut(BaseModel):
    id: UUID
    feed: FeedParam
    plant_id: UUID | None
    source: Literal["upload", "api"]
    file_document_id: UUID | None
    uploaded_by: UUID | None
    as_on_date: date
    rows_total: int
    rows_loaded: int
    status: RunStatus
    error_count: int
    created_at: datetime


class SyncRunPage(BaseModel):
    items: list[SyncRunOut]
    next_cursor: str | None = None
