"""Declarative base and shared columns. The migrations own the schema; these classes only map it.

Values set by the database (defaults, reference numbers, plant_id copies, created_by, updated_at) are
read back on flush. There are no relationships, so flush a parent before adding its children.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Date, DateTime, FetchedValue, ForeignKey, LargeBinary, Numeric, Text, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedColumn, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {
        str: Text(),
        bytes: LargeBinary(),
        datetime: DateTime(timezone=True),
        date: Date(),
        Decimal: Numeric(18, 2),
        UUID: Uuid(),
    }
    __mapper_args__ = {"eager_defaults": True}


def secret() -> MappedColumn[Any]:
    """A hash or secret the application may write but the database will not let it read."""
    return mapped_column(deferred=True, deferred_raiseload=True)


class Record(Base):
    """Columns every business table has. Rows are never deleted: set deleted_at."""

    __abstract__ = True

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(server_default=FetchedValue())
    created_by: Mapped[UUID | None] = mapped_column(server_default=FetchedValue())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=FetchedValue(), server_onupdate=FetchedValue()
    )
    updated_by: Mapped[UUID | None] = mapped_column(
        server_default=FetchedValue(), server_onupdate=FetchedValue()
    )
    deleted_at: Mapped[datetime | None]
    deleted_by: Mapped[UUID | None] = mapped_column(server_onupdate=FetchedValue())


class TenantRecord(Record):
    """A record owned by one company."""

    __abstract__ = True

    group_id: Mapped[UUID] = mapped_column(ForeignKey("groups.id"))
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"))
