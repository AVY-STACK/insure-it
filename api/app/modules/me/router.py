from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.core.session import ApiRoute, RequestContext, platform, signed_in
from app.modules.auth.schemas import EmptyBody
from app.modules.me import service
from app.modules.me.schemas import (
    CurrentUser,
    NotificationPage,
    Preferences,
    PreferencesUpdate,
)

router = APIRouter(tags=["me"], route_class=ApiRoute)
Me = Annotated[RequestContext, Depends(signed_in(), scope="function")]
Platform = Annotated[RequestContext, Depends(platform(), scope="function")]


@router.get("/me", response_model=CurrentUser)
async def me(rc: Me) -> CurrentUser:
    return await service.current_user(rc)


@router.patch("/me/preferences", response_model=Preferences)
async def update_preferences(body: PreferencesUpdate, rc: Me) -> Preferences:
    return await service.update_preferences(rc, body)


@router.get("/notifications", response_model=NotificationPage)
async def notifications(
    rc: Me,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
) -> NotificationPage:
    return await service.notifications(rc, limit, cursor)


@router.post("/notifications/read-all", status_code=204)
async def read_all(_: EmptyBody, rc: Me) -> Response:
    await service.mark_all_read(rc)
    return Response(status_code=204)


@router.post("/notifications/{notification_id}/read", status_code=204)
async def read_one(notification_id: UUID, _: EmptyBody, rc: Me) -> Response:
    await service.mark_read(rc, notification_id)
    return Response(status_code=204)


@router.post("/support-sessions/current/leave", status_code=204)
async def leave_support_session(_: EmptyBody, rc: Platform) -> Response:
    """Support sessions are stateless: the grant decides, the client just stops sending X-Company-Id."""
    if rc.company_id is not None:
        await rc.audit("support.session_left", "companies", rc.company_id, company_id=rc.company_id)
    return Response(status_code=204)
