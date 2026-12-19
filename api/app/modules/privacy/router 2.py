from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.session import ApiRoute, RequestContext, admin, signed_in
from app.modules.privacy import service
from app.modules.privacy.schemas import (
    ConsentList,
    GiveConsent,
    NoticeCreate,
    NoticeList,
    NoticeOut,
    NoticeUpdate,
    RecordType,
    RetentionList,
    RetentionRuleOut,
    RetentionRuleSet,
    WithdrawIn,
    WithdrawOut,
)

router = APIRouter(tags=["privacy"], route_class=ApiRoute)
Anyone = Annotated[RequestContext, Depends(signed_in(), scope="function")]
PlatformAdmin = Annotated[RequestContext, Depends(admin("platform"), scope="function")]


@router.get("/consent-notices", response_model=NoticeList)
async def list_notices(rc: Anyone) -> NoticeList:
    return await service.list_notices(rc)


@router.post("/consent-notices", response_model=NoticeOut, status_code=201)
async def create_notice(body: NoticeCreate, rc: PlatformAdmin) -> NoticeOut:
    return await service.create_notice(rc, body.purpose, body.text)


@router.patch("/consent-notices/{notice_id}", response_model=NoticeOut)
async def update_notice(notice_id: UUID, body: NoticeUpdate, rc: PlatformAdmin) -> NoticeOut:
    return await service.update_notice(rc, notice_id, body.text)


@router.post("/consent-notices/{notice_id}/publish", response_model=NoticeOut)
async def publish_notice(notice_id: UUID, rc: PlatformAdmin) -> NoticeOut:
    return await service.publish_notice(rc, notice_id)


@router.get("/me/privacy", response_model=ConsentList)
async def my_privacy(rc: Anyone) -> ConsentList:
    return await service.my_consents(rc)


@router.post("/me/privacy/consent", status_code=204)
async def give_consent(body: GiveConsent, rc: Anyone) -> None:
    await service.give_own_consent(rc, body.purpose, body.notice_version)


@router.post("/me/privacy/withdraw", response_model=WithdrawOut)
async def withdraw_own(body: WithdrawIn, rc: Anyone) -> WithdrawOut:
    return await service.withdraw(rc, rc.principal.user_id, body.purpose, body.reason)


@router.get("/users/{user_id}/consent", response_model=ConsentList)
async def user_consents(user_id: UUID, rc: Anyone) -> ConsentList:
    return await service.consents_of(rc, user_id)


@router.post("/users/{user_id}/withdraw-consent", response_model=WithdrawOut)
async def withdraw_for(user_id: UUID, body: WithdrawIn, rc: Anyone) -> WithdrawOut:
    return await service.withdraw(rc, user_id, body.purpose, body.reason)


@router.get("/retention-rules", response_model=RetentionList)
async def retention_rules(rc: PlatformAdmin) -> RetentionList:
    return await service.list_rules(rc)


@router.put("/retention-rules/{record_type}", response_model=RetentionRuleOut)
async def set_retention_rule(
    record_type: RecordType, body: RetentionRuleSet, rc: PlatformAdmin
) -> RetentionRuleOut:
    return await service.set_rule(rc, record_type, body)
