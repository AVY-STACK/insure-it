"""Audit log reading. Who sees which rows is decided by the database policy (tier, scope, support
sessions); this module only filters and pages."""

import io
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from openpyxl import Workbook
from sqlalchemy import text

from app.core.exports import neutralise_row
from app.core.pagination import decode_cursor, make_page
from app.core.session import RequestContext
from app.modules.audit_log.schemas import AuditOut, AuditPage

EXPORT_ROWS = 10_000
_COLS = (
    "id, at, actor_id, actor_tier, support_session, group_id, company_id, action, entity_type,"
    " entity_id, before, after"
)


@dataclass(frozen=True)
class Filters:
    since: datetime | None = None
    until: datetime | None = None
    action: str | None = None
    entity_type: str | None = None
    actor_id: UUID | None = None


_WHERE = (
    " WHERE (CAST(:since AS timestamptz) IS NULL OR at >= :since)"
    " AND (CAST(:until AS timestamptz) IS NULL OR at < :until)"
    " AND (CAST(:action AS text) IS NULL OR action LIKE :action || '%')"
    " AND (CAST(:etype AS text) IS NULL OR entity_type = :etype)"
    " AND (CAST(:actor AS uuid) IS NULL OR actor_id = :actor)"
    " AND (CAST(:company AS uuid) IS NULL OR company_id = :company)"
)


def _args(rc: RequestContext, f: Filters) -> dict[str, object]:
    return {
        "since": f.since, "until": f.until,
        "action": (f.action or "").replace("%", "").replace("_", "\\_") or None,
        "etype": f.entity_type, "actor": f.actor_id,
        "company": rc.company_id if rc.principal.tier != "platform" or rc.support_mode else None,
    }  # fmt: skip


async def list_events(rc: RequestContext, limit: int, cursor: str | None, f: Filters) -> AuditPage:
    c = decode_cursor(cursor)
    rows = (
        await rc.session.execute(
            text(
                f"SELECT {_COLS} FROM audit_log"  # noqa: S608  # nosec B608
                + _WHERE  # nosec B608
                + " AND (CAST(:ts AS timestamptz) IS NULL OR at < :ts OR (at = :ts AND id > :id))"
                " ORDER BY at DESC, id ASC LIMIT :n"
            ),
            {
                **_args(rc, f),
                "ts": c.created_at if c else None,
                "id": c.id if c else UUID(int=0),
                "n": limit + 1,
            },
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.at, r.id))
    return AuditPage(items=[AuditOut(**r._mapping) for r in page.items], next_cursor=page.next_cursor)


async def export_xlsx(rc: RequestContext, f: Filters) -> bytes:
    rows = (
        await rc.session.execute(
            text(f"SELECT {_COLS} FROM audit_log" + _WHERE + " ORDER BY at DESC, id ASC LIMIT :n"),  # noqa: S608  # nosec B608
            {**_args(rc, f), "n": EXPORT_ROWS},
        )
    ).all()
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Audit log")
    ws.append(["When (UTC)", "Actor tier", "Support session", "Action", "Entity", "Entity id", "Company"])
    for r in rows:
        ws.append(
            neutralise_row(
                [
                    r.at.isoformat(),
                    r.actor_tier,
                    r.support_session,
                    r.action,
                    r.entity_type,
                    str(r.entity_id) if r.entity_id else None,
                    str(r.company_id) if r.company_id else None,
                ]
            )
        )
    buf = io.BytesIO()
    wb.save(buf)
    await rc.audit("audit.export", "audit_log", after={"rows": len(rows)}, company_id=rc.company_id)
    return buf.getvalue()
