"""Tenant context: the only input PostgreSQL RLS trusts. Built from the session, never the request."""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

Tier = Literal["platform", "group", "company"]


@dataclass(frozen=True, slots=True)
class TenantContext:
    user_id: UUID | None
    tier: Tier | None
    group_id: UUID | None = None
    company_id: UUID | None = None
    plant_ids: tuple[UUID, ...] | None = None  # None = no plant restriction
    is_admin: bool = False  # the database refuses changes to users, roles and support access without it
    request_id: UUID = field(default_factory=uuid4)
    ip: str | None = None


_SET = text(
    "SELECT set_config('app.user_id', :u, true), set_config('app.tier', :t, true),"
    " set_config('app.group_id', :g, true), set_config('app.company_id', :c, true),"
    " set_config('app.plant_ids', :p, true), set_config('app.request_id', :r, true),"
    " set_config('app.is_admin', :a, true)"
)


async def apply_context(session: AsyncSession, ctx: TenantContext) -> None:
    """Set the context for the current transaction only (the SET LOCAL equivalent)."""
    plants = "*" if ctx.plant_ids is None else "{" + ",".join(map(str, ctx.plant_ids)) + "}"
    await session.execute(
        _SET,
        {
            "u": str(ctx.user_id or ""),
            "t": ctx.tier or "",
            "g": str(ctx.group_id or ""),
            "c": str(ctx.company_id or ""),
            "p": plants,
            "r": str(ctx.request_id),
            "a": "on" if ctx.is_admin else "",
        },
    )
