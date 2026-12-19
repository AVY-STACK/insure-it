from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.core.session import ApiRoute, RequestContext, admin, signed_in
from app.modules.common import CursorParam, Limit
from app.modules.library import service
from app.modules.library.schemas import (
    CategoryIn,
    CategoryRow,
    CategoryUpdate,
    ChecklistIn,
    ChecklistOut,
    ChecklistUpdate,
    ClaimStage,
    InsurerIn,
    InsurerOut,
    InsurerUpdate,
    LetterTemplateOut,
    Page,
    PolicyTypeIn,
    PolicyTypeOut,
    PolicyTypeUpdate,
    TimelineIn,
    TimelineOut,
)

router = APIRouter(tags=["library"], route_class=ApiRoute)
Anyone = Annotated[RequestContext, Depends(signed_in(), scope="function")]
Platform = Annotated[RequestContext, Depends(admin("platform"), scope="function")]


@router.get("/policy-types", response_model=Page[PolicyTypeOut])
async def list_types(rc: Anyone, limit: Limit = 25, cursor: CursorParam = None) -> Page[PolicyTypeOut]:
    return await service.list_types(rc, limit, cursor)


@router.post("/policy-types", response_model=PolicyTypeOut, status_code=201)
async def create_type(body: PolicyTypeIn, rc: Platform) -> PolicyTypeOut:
    return await service.create_type(rc, body)


@router.patch("/policy-types/{type_id}", response_model=PolicyTypeOut)
async def update_type(type_id: UUID, body: PolicyTypeUpdate, rc: Platform) -> PolicyTypeOut:
    return await service.update_type(rc, type_id, body)


@router.get("/insurers", response_model=Page[InsurerOut])
async def list_insurers(
    rc: Anyone,
    limit: Limit = 25,
    cursor: CursorParam = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[InsurerOut]:
    return await service.list_insurers(rc, limit, cursor, q)


@router.post("/insurers", response_model=InsurerOut, status_code=201)
async def create_insurer(body: InsurerIn, rc: Platform) -> InsurerOut:
    return await service.create_insurer(rc, body)


@router.patch("/insurers/{insurer_id}", response_model=InsurerOut)
async def update_insurer(insurer_id: UUID, body: InsurerUpdate, rc: Platform) -> InsurerOut:
    return await service.update_insurer(rc, insurer_id, body)


@router.delete("/insurers/{insurer_id}", status_code=204)
async def delete_insurer(insurer_id: UUID, rc: Platform) -> Response:
    await service.delete_insurer(rc, insurer_id)
    return Response(status_code=204)


@router.get("/timeline-defaults", response_model=Page[TimelineOut])
async def list_timelines(
    rc: Anyone, limit: Limit = 25, cursor: CursorParam = None, policy_type_id: UUID | None = None,
    insurer_id: UUID | None = None,
) -> Page[TimelineOut]:  # fmt: skip
    return await service.list_timelines(rc, limit, cursor, policy_type_id, insurer_id)


@router.put("/timeline-defaults/{policy_type_id}/{insurer_id}", response_model=TimelineOut)
async def put_timeline(policy_type_id: UUID, insurer_id: UUID, body: TimelineIn, rc: Platform) -> TimelineOut:
    return await service.put_timeline(rc, policy_type_id, insurer_id, body)


@router.delete("/timeline-defaults/{default_id}", status_code=204)
async def delete_timeline(default_id: UUID, rc: Platform) -> Response:
    await service.delete_timeline(rc, default_id)
    return Response(status_code=204)


@router.post("/document-categories", response_model=CategoryRow, status_code=201)
async def create_category(body: CategoryIn, rc: Platform) -> CategoryRow:
    return await service.create_category(rc, body)


@router.patch("/document-categories/{category_id}", response_model=CategoryRow)
async def update_category(category_id: UUID, body: CategoryUpdate, rc: Platform) -> CategoryRow:
    return await service.update_category(rc, category_id, body)


@router.get("/checklist-items", response_model=Page[ChecklistOut])
async def list_checklist(
    rc: Anyone, limit: Limit = 25, cursor: CursorParam = None, policy_type_id: UUID | None = None,
    insurer_id: UUID | None = None, claim_stage: ClaimStage | None = None,
) -> Page[ChecklistOut]:  # fmt: skip
    return await service.list_checklist(rc, limit, cursor, policy_type_id, insurer_id, claim_stage)


@router.post("/checklist-items", response_model=ChecklistOut, status_code=201)
async def create_checklist(body: ChecklistIn, rc: Platform) -> ChecklistOut:
    return await service.create_checklist(rc, body)


@router.patch("/checklist-items/{item_id}", response_model=ChecklistOut)
async def update_checklist(item_id: UUID, body: ChecklistUpdate, rc: Platform) -> ChecklistOut:
    return await service.update_checklist(rc, item_id, body)


@router.delete("/checklist-items/{item_id}", status_code=204)
async def delete_checklist(item_id: UUID, rc: Platform) -> Response:
    await service.delete_checklist(rc, item_id)
    return Response(status_code=204)


@router.get("/letter-templates", response_model=Page[LetterTemplateOut])
async def list_letters(rc: Anyone, limit: Limit = 25, cursor: CursorParam = None) -> Page[LetterTemplateOut]:
    return await service.list_letters(rc, limit, cursor)
