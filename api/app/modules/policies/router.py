from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.session import ApiRoute, RequestContext, signed_in
from app.modules.common import CursorParam, Limit
from app.modules.policies import service
from app.modules.policies.schemas import (
    CoverageReplace,
    InstalmentOut,
    InstalmentUpdate,
    PaymentIn,
    PolicyIn,
    PolicyOut,
    PolicyPage,
    PolicyStatus,
    PolicyUpdate,
)

router = APIRouter(tags=["policies"], route_class=ApiRoute)
# Each service call checks its own permission: platform people read through a support grant, others by role.
Anyone = Annotated[RequestContext, Depends(signed_in(), scope="function")]


@router.get("/policies", response_model=PolicyPage)
async def list_policies(
    rc: Anyone, limit: Limit = 25, cursor: CursorParam = None, policy_type_id: UUID | None = None,
    insurer_id: UUID | None = None, plant_id: UUID | None = None, status: PolicyStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> PolicyPage:  # fmt: skip
    return await service.list_policies(
        rc, limit, cursor, policy_type_id=policy_type_id, insurer_id=insurer_id, plant_id=plant_id,
        status=status, q=q,
    )  # fmt: skip


@router.post("/policies", response_model=PolicyOut, status_code=201)
async def create_policy(body: PolicyIn, rc: Anyone) -> PolicyOut:
    return await service.create(rc, body)


@router.get("/policies/{policy_id}", response_model=PolicyOut)
async def get_policy(policy_id: UUID, rc: Anyone) -> PolicyOut:
    return await service.get(rc, policy_id)


@router.patch("/policies/{policy_id}", response_model=PolicyOut)
async def update_policy(policy_id: UUID, body: PolicyUpdate, rc: Anyone) -> PolicyOut:
    return await service.update(rc, policy_id, body)


@router.put("/policies/{policy_id}/coverage", response_model=PolicyOut)
async def replace_coverage(policy_id: UUID, body: CoverageReplace, rc: Anyone) -> PolicyOut:
    return await service.replace_coverage(rc, policy_id, body.lines)


@router.patch("/policies/{policy_id}/instalments/{instalment_id}", response_model=InstalmentOut)
async def update_instalment(
    policy_id: UUID, instalment_id: UUID, body: InstalmentUpdate, rc: Anyone
) -> InstalmentOut:
    return await service.update_instalment(rc, policy_id, instalment_id, body)


@router.post("/policies/{policy_id}/instalments/{instalment_id}/payment", response_model=InstalmentOut)
async def record_payment(policy_id: UUID, instalment_id: UUID, body: PaymentIn, rc: Anyone) -> InstalmentOut:
    return await service.record_payment(rc, policy_id, instalment_id, body)
