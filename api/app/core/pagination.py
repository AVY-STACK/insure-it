"""Keyset (cursor) pagination, ordered by created_at DESC, id ASC to match the tenant indexes
`(company_id, created_at DESC, id)`. Fetch `limit + 1` rows and pass them to `make_page`."""

import base64
import binascii
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, true
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import Problem

DEFAULT_LIMIT = 25
MAX_LIMIT = 100


@dataclass(frozen=True, slots=True)
class Cursor:
    created_at: datetime
    id: UUID


class PageParams(BaseModel):
    limit: int = Field(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)
    cursor: str | None = Field(None, max_length=256)


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


def encode_cursor(cursor: Cursor) -> str:
    raw = json.dumps([cursor.created_at.isoformat(), str(cursor.id)], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(raw: str | None) -> Cursor | None:
    if raw is None:
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        ts, ident = data
        created = datetime.fromisoformat(ts)
        if created.tzinfo is None:
            raise ValueError("naive")
        return Cursor(created, UUID(ident))
    except (ValueError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise Problem(400, "invalid_cursor", "The cursor is not valid.") from exc


def keyset_filter(
    created_at: ColumnElement[datetime], id_: ColumnElement[UUID], cursor: Cursor | None
) -> ColumnElement[bool]:
    """Rows strictly after the cursor in (created_at DESC, id ASC) order."""
    if cursor is None:
        return true()
    return or_(created_at < cursor.created_at, and_(created_at == cursor.created_at, id_ > cursor.id))


def keyset_order(
    created_at: ColumnElement[datetime], id_: ColumnElement[UUID]
) -> tuple[ColumnElement[datetime], ColumnElement[UUID]]:
    return created_at.desc(), id_.asc()


def make_page[T](rows: Sequence[T], limit: int, position: Callable[[T], tuple[datetime, UUID]]) -> Page[T]:
    """`rows` were fetched with LIMIT limit + 1; the extra row only signals that another page exists."""
    items = list(rows[:limit])
    next_cursor = None
    if len(rows) > limit and items:
        created, ident = position(items[-1])
        next_cursor = encode_cursor(Cursor(created, ident))
    return Page[T](items=items, next_cursor=next_cursor)
