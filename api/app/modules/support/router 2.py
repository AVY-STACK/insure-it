from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.session import ApiRoute, RequestContext, admin
from app.modules.common import CursorParam, Limit
from app.modules.support import service
from app.modules.support.schemas import GrantCreate, GrantOut, GrantPage

router = APIRouter(tags=["support"], route_class=ApiRoute)
Customer = Annotated[RequestContext, Depends(admin("group", "company"), scope="function")]
Platform = Annotated[RequestContext, Depends(admin("platform"), scope="function")]


@router.post("/support-grants", response_model=GrantOut, status_code=201)
async def create_grant(body: GrantCreate, rc: Customer) -> GrantOut:
    return await service.create(rc, body)


@router.get("/support-grants", response_model=GrantPage)
async def list_grants(rc: Customer, limit: Limit = 25, cursor: CursorParam = None) -> GrantPage:
    return await service.list_grants(rc, limit, cursor, active_only=False)


@router.post("/support-grants/{grant_id}/revoke", response_model=GrantOut)
async def revoke_grant(grant_id: UUID, rc: Customer) -> GrantOut:
    return await service.revoke(rc, grant_id)


@router.get("/platform/support-grants", response_model=GrantPage)
async def active_grants(rc: Platform, limit: Limit = 25, cursor: CursorParam = None) -> GrantPage:
    return await service.list_grants(rc, limit, cursor, active_only=True)
