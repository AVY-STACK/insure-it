from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.core.session import ApiRoute, RequestContext, admin
from app.modules.audit_log import service
from app.modules.audit_log.schemas import AuditPage
from app.modules.audit_log.service import Filters
from app.modules.common import CursorParam, Limit

router = APIRouter(tags=["audit"], route_class=ApiRoute)
Viewer = Annotated[RequestContext, Depends(admin("company", "group", "platform"), scope="function")]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _filters(
    since: datetime | None = None,
    until: datetime | None = None,
    action: Annotated[str | None, Query(max_length=64, pattern=r"^[a-z_.]*$")] = None,
    entity_type: Annotated[str | None, Query(max_length=64, pattern=r"^[a-z_]*$")] = None,
    actor_id: UUID | None = None,
) -> Filters:
    return Filters(since, until, action or None, entity_type or None, actor_id)


FilterDep = Annotated[Filters, Depends(_filters)]


@router.get("/audit-log", response_model=AuditPage)
async def list_audit(rc: Viewer, f: FilterDep, limit: Limit = 50, cursor: CursorParam = None) -> AuditPage:
    return await service.list_events(rc, limit, cursor, f)


@router.get("/audit-log/export")
async def export_audit(rc: Viewer, f: FilterDep) -> Response:
    data = await service.export_xlsx(rc, f)
    return Response(
        data,
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="audit-log.xlsx"', "Cache-Control": "no-store"},
    )
