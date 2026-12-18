"""ERP data from file uploads (migration 0005)."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import FetchedValue, ForeignKey, Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantRecord
from app.models.enums import Feed, FeedSourceKind, StockCategory, SyncRunStatus


class ErpConnection(TenantRecord):
    __tablename__ = "erp_connections"

    plant_id: Mapped[UUID | None] = mapped_column(ForeignKey("plants.id"))
    feed: Mapped[Feed] = mapped_column(Text)
    source: Mapped[FeedSourceKind] = mapped_column(Text, server_default=FetchedValue())
    schedule_day: Mapped[int] = mapped_column(SmallInteger, server_default=FetchedValue())


class ColumnMapping(TenantRecord):
    __tablename__ = "column_mappings"

    feed: Mapped[Feed] = mapped_column(Text)
    source_column: Mapped[str]
    portal_field: Mapped[str]


class SyncRun(TenantRecord):
    __tablename__ = "sync_runs"

    plant_id: Mapped[UUID | None] = mapped_column(ForeignKey("plants.id"))
    feed: Mapped[Feed] = mapped_column(Text)
    source: Mapped[FeedSourceKind] = mapped_column(Text, server_default=FetchedValue())
    file_document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id"))
    uploaded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    as_on_date: Mapped[date]
    rows_total: Mapped[int] = mapped_column(server_default=FetchedValue())
    rows_loaded: Mapped[int] = mapped_column(server_default=FetchedValue())
    status: Mapped[SyncRunStatus] = mapped_column(Text, server_default=FetchedValue())
    errors: Mapped[list[dict[str, object]]] = mapped_column(JSONB, server_default=FetchedValue())


class Asset(TenantRecord):
    __tablename__ = "assets"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"))
    erp_asset_no: Mapped[str]
    asset_class: Mapped[str]
    description: Mapped[str] = mapped_column(server_default=FetchedValue())
    acquisition_value: Mapped[Decimal]
    book_value: Mapped[Decimal]
    as_on_date: Mapped[date]
    sync_run_id: Mapped[UUID] = mapped_column(ForeignKey("sync_runs.id"))


class StockValuation(TenantRecord):
    __tablename__ = "stock_valuations"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"))
    storage_location_id: Mapped[UUID] = mapped_column(ForeignKey("storage_locations.id"))
    category: Mapped[StockCategory] = mapped_column(Text)
    material: Mapped[str | None]
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3))
    value: Mapped[Decimal]
    as_on_date: Mapped[date]
    sync_run_id: Mapped[UUID] = mapped_column(ForeignKey("sync_runs.id"))
