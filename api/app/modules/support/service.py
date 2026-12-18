"""Support access grants. The customer gives the platform team time-limited access; the database
enforces the 30-day cap, the immutability and who stamped the grant."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.errors import Problem
from app.core.pagination import make_page
from app.core.session import RequestContext
from app.modules.common import forbidden, not_found
from app.modules.support.schemas import GrantCreate, GrantOut, GrantPage
from app.modules.tenancy.service import _PAGE, page_args

_COLS = (
    "id, scope, group_id, company_id, mode, starts_at, ends_at, reason, granted_by, revoked_at, created_at,"
    " (revoked_at IS NULL AND starts_at <= now() AND ends_at > now()) AS active"
)
MAX_DAYS = 30


def _out(r: object) -> GrantOut:
    m = r._mapping  # type: ignore[attr-defined]
    return GrantOut(**{k: v for k, v in m.items() if k != "created_at"})


async def create(rc: RequestContext, body: GrantCreate) -> GrantOut:
    p = rc.principal
    now = datetime.now(UTC)
    if body.ends_at <= now:
        raise Problem(422, "invalid_data", "The end time must be in the future.")
    if body.ends_at > now + timedelta(days=MAX_DAYS):
        raise Problem(422, "invalid_data", f"Access can last at most {MAX_DAYS} days.")
    if p.tier == "company":
        if body.scope != "company" or (body.company_id not in (None, p.company_id)):
            raise forbidden("A Company Admin can only open access to their own company.")
        company_id: UUID | None = p.company_id
    elif body.scope == "company":
        if body.company_id is None:
            raise Problem(422, "invalid_data", "Choose the company.")
        company_id = body.company_id
        row = (
            await rc.session.execute(
                text("SELECT 1 FROM companies WHERE id = :c AND group_id = :g AND deleted_at IS NULL"),
                {"c": company_id, "g": p.group_id},
            )
        ).first()
        if row is None:
            raise not_found()
    else:
        if body.company_id is not None:
            raise Problem(422, "invalid_data", "A group-wide grant has no company.")
        company_id = None
    gid = uuid4()
    await rc.session.execute(
        text(
            "INSERT INTO support_grants (id, scope, group_id, company_id, mode, ends_at, reason, granted_by)"
            " VALUES (:i, :s, :g, :c, :m, :e, :r, :u)"
        ),
        {
            "i": gid, "s": body.scope, "g": p.group_id, "c": company_id, "m": body.mode,
            "e": body.ends_at, "r": body.reason, "u": p.user_id,
        },
    )  # fmt: skip
    grant = await get(rc, gid)
    await rc.audit(
        "support.grant",
        "support_grants",
        gid,
        after={
            "scope": body.scope,
            "mode": body.mode,
            "ends_at": body.ends_at.isoformat(),
            "reason": body.reason,
        },
        company_id=company_id,
        group_id=p.group_id,
    )
    return grant


async def get(rc: RequestContext, gid: UUID) -> GrantOut:
    row = (
        await rc.session.execute(text(f"SELECT {_COLS} FROM support_grants WHERE id = :i"), {"i": gid})  # noqa: S608  # nosec B608
    ).first()
    if row is None:
        raise not_found()
    return _out(row)


async def list_grants(rc: RequestContext, limit: int, cursor: str | None, *, active_only: bool) -> GrantPage:
    extra = " AND revoked_at IS NULL AND ends_at > now()" if active_only else ""
    rows = (
        await rc.session.execute(
            text(f"SELECT {_COLS} FROM support_grants g WHERE true{extra}" + _PAGE.format(c="g")),  # noqa: S608  # nosec B608
            page_args(cursor, limit),
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return GrantPage(items=[_out(r) for r in page.items], next_cursor=page.next_cursor)


async def revoke(rc: RequestContext, gid: UUID) -> GrantOut:
    before = await get(rc, gid)
    if before.revoked_at is not None:
        raise Problem(409, "conflict", "This access was already ended.")
    await rc.session.execute(text("UPDATE support_grants SET revoked_at = now() WHERE id = :i"), {"i": gid})
    await rc.audit(
        "support.revoke",
        "support_grants",
        gid,
        before={"active": before.active},
        after={"active": False},
        company_id=before.company_id,
        group_id=before.group_id,
    )
    return await get(rc, gid)
