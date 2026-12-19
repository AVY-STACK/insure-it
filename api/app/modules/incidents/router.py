from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.session import ApiRoute, RequestContext, signed_in
from app.modules.common import CursorParam, Limit
from app.modules.incidents import service
from app.modules.incidents.schemas import CloseIn, IncidentDetail, IncidentIn, IncidentPage

router = APIRouter(tags=["incidents"], route_class=ApiRoute)
Anyone = Annotated[RequestContext, Depends(signed_in(), scope="function")]  # permissions checked per action


@router.post("/incidents", response_model=IncidentDetail, status_code=201)
async def report_incident(body: IncidentIn, rc: Anyone) -> IncidentDetail:
    return await service.report(rc, body)


@router.get("/incidents", response_model=IncidentPage)
async def list_incidents(
    rc: Anyone, limit: Limit = 25, cursor: CursorParam = None, plant_id: UUID | None = None,
    status: Annotated[Literal["reported", "under_review", "claim_opened", "closed_no_claim"] | None, Query()] = None,
) -> IncidentPage:  # fmt: skip
    return await service.list_incidents(rc, limit, cursor, status, plant_id)


@router.get("/incidents/{incident_id}", response_model=IncidentDetail)
async def get_incident(incident_id: UUID, rc: Anyone) -> IncidentDetail:
    return await service.detail(rc, incident_id)


@router.post("/incidents/{incident_id}/close", response_model=IncidentDetail)
async def close_incident(incident_id: UUID, body: CloseIn, rc: Anyone) -> IncidentDetail:
    return await service.close_without_claim(rc, incident_id, body.reason)
