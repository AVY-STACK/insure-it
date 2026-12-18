"""Small helpers shared by the module services."""

from typing import Annotated
from uuid import UUID

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Problem
from app.core.pagination import DEFAULT_LIMIT, MAX_LIMIT


class Strict(BaseModel):
    """Request bodies refuse unknown fields: no mass assignment of group, company, status or actors."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConsentIn(Strict):
    notice_version: int = Field(ge=1)
    purpose: str = Field(pattern=r"^[a-z_]{1,64}$")


Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
CursorParam = Annotated[str | None, Query(max_length=256)]
DEFAULT_PAGE = DEFAULT_LIMIT


def not_found() -> Problem:
    return Problem(404, "not_found", "Not found.")


def forbidden(detail: str = "You do not have access to this.") -> Problem:
    return Problem(403, "forbidden", detail)


async def exists(session: AsyncSession, table: str, ident: UUID, **where: object) -> bool:
    """Is the live row visible to this session? Used to answer 404 before any change."""
    clauses = "".join(f" AND {k} = :{k}" for k in where)
    row = await session.execute(
        text(f"SELECT 1 FROM {table} WHERE id = :id AND deleted_at IS NULL{clauses}"),  # noqa: S608  # nosec B608
        {"id": ident, **where},
    )
    return row.first() is not None
