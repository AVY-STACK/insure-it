from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.core.session import ApiRoute, RequestContext, admin
from app.modules.common import CursorParam, Limit
from app.modules.tenancy import service
from app.modules.tenancy.schemas import (
    ActivateIn,
    CompanyCreate,
    CompanyOptions,
    CompanyOut,
    CompanyPage,
    CompanyUpdate,
    DomainIn,
    DomainList,
    DomainOut,
    GroupCreate,
    GroupOut,
    GroupPage,
    GroupUpdate,
    PauseIn,
    PlantIn,
    PlantOut,
    PlantPage,
    PlantUpdate,
    PlatformOverview,
    StorageIn,
    StorageList,
    StorageOut,
    StorageUpdate,
    SubscriptionOut,
    SubscriptionPage,
)

router = APIRouter(tags=["tenancy"], route_class=ApiRoute)
PlatformAdmin = Annotated[RequestContext, Depends(admin("platform"), scope="function")]
GroupAdmin = Annotated[RequestContext, Depends(admin("group"), scope="function")]
GroupOrCompanyAdmin = Annotated[RequestContext, Depends(admin("group", "company"), scope="function")]
PlatformOrGroupAdmin = Annotated[RequestContext, Depends(admin("platform", "group"), scope="function")]
AnyAdmin = Annotated[RequestContext, Depends(admin("company", "group", "platform"), scope="function")]


@router.post("/groups", response_model=GroupOut, status_code=201)
async def create_group(body: GroupCreate, rc: PlatformAdmin) -> GroupOut:
    return await service.create_group(rc, body)


@router.get("/groups", response_model=GroupPage)
async def list_groups(
    rc: PlatformAdmin, limit: Limit = 25, cursor: CursorParam = None,
    status: Annotated[str | None, Query(pattern="^(active|inactive)$")] = None,
) -> GroupPage:  # fmt: skip
    return await service.list_groups(rc, limit, cursor, status)


@router.get("/groups/{group_id}", response_model=GroupOut)
async def get_group(group_id: UUID, rc: PlatformAdmin) -> GroupOut:
    return await service.get_group(rc, group_id)


@router.patch("/groups/{group_id}", response_model=GroupOut)
async def update_group(group_id: UUID, body: GroupUpdate, rc: PlatformAdmin) -> GroupOut:
    return await service.update_group(rc, group_id, body)


@router.get("/platform/overview", response_model=PlatformOverview)
async def platform_overview(rc: PlatformAdmin) -> PlatformOverview:
    return await service.platform_overview(rc)


@router.post("/companies", response_model=CompanyOut, status_code=201)
async def create_company(body: CompanyCreate, rc: GroupAdmin) -> CompanyOut:
    return await service.create_company(rc, body)


@router.get("/companies", response_model=CompanyPage)
async def list_companies(rc: GroupAdmin, limit: Limit = 25, cursor: CursorParam = None) -> CompanyPage:
    return await service.list_companies(rc, limit, cursor)


@router.get("/group/companies", response_model=CompanyOptions)
async def group_companies(rc: GroupAdmin, limit: Limit = 100, cursor: CursorParam = None) -> CompanyOptions:
    """The company switcher's list."""
    return await service.company_options(rc, limit, cursor)


@router.get("/companies/{company_id}", response_model=CompanyOut)
async def get_company(company_id: UUID, rc: GroupOrCompanyAdmin) -> CompanyOut:
    return await service.get_company(rc, company_id)


@router.patch("/companies/{company_id}", response_model=CompanyOut)
async def update_company(company_id: UUID, body: CompanyUpdate, rc: GroupOrCompanyAdmin) -> CompanyOut:
    return await service.update_company(rc, company_id, body)


@router.post("/companies/{company_id}/pause", response_model=CompanyOut)
async def pause_company(company_id: UUID, body: PauseIn, rc: GroupAdmin) -> CompanyOut:
    return await service.set_paused(rc, company_id, True, body.reason)


@router.post("/companies/{company_id}/unpause", response_model=CompanyOut)
async def unpause_company(company_id: UUID, rc: GroupAdmin) -> CompanyOut:
    return await service.set_paused(rc, company_id, False, None)


@router.post("/companies/{company_id}/subscription-requests", response_model=SubscriptionOut, status_code=201)
async def request_subscription(company_id: UUID, rc: GroupAdmin) -> SubscriptionOut:
    return await service.request_subscription(rc, company_id)


@router.get("/subscriptions", response_model=SubscriptionPage)
async def list_subscriptions(
    rc: PlatformOrGroupAdmin, limit: Limit = 25, cursor: CursorParam = None,
    status: Annotated[str | None, Query(pattern="^(requested|active|ended)$")] = None,
    ending_in_days: Annotated[int | None, Query(ge=1, le=366)] = None,
) -> SubscriptionPage:  # fmt: skip
    return await service.list_subscriptions(rc, limit, cursor, status, ending_in_days)


@router.post("/subscriptions/{subscription_id}/activate", response_model=SubscriptionOut)
async def activate_subscription(
    subscription_id: UUID, body: ActivateIn, rc: PlatformAdmin
) -> SubscriptionOut:
    return await service.activate_subscription(rc, subscription_id, body)


@router.post("/subscriptions/{subscription_id}/end", response_model=SubscriptionOut)
async def end_subscription(subscription_id: UUID, rc: PlatformAdmin) -> SubscriptionOut:
    return await service.end_subscription(rc, subscription_id)


@router.post("/plants", response_model=PlantOut, status_code=201)
async def create_plant(body: PlantIn, rc: AnyAdmin) -> PlantOut:
    return await service.create_plant(rc, body)


@router.get("/plants", response_model=PlantPage)
async def list_plants(rc: AnyAdmin, limit: Limit = 25, cursor: CursorParam = None) -> PlantPage:
    return await service.list_plants(rc, limit, cursor)


@router.get("/plants/{plant_id}", response_model=PlantOut)
async def get_plant(plant_id: UUID, rc: AnyAdmin) -> PlantOut:
    return await service.get_plant(rc, plant_id)


@router.patch("/plants/{plant_id}", response_model=PlantOut)
async def update_plant(plant_id: UUID, body: PlantUpdate, rc: AnyAdmin) -> PlantOut:
    return await service.update_plant(rc, plant_id, body)


@router.delete("/plants/{plant_id}", status_code=204)
async def delete_plant(plant_id: UUID, rc: AnyAdmin) -> Response:
    await service.delete_plant(rc, plant_id)
    return Response(status_code=204)


@router.post("/plants/{plant_id}/storage-locations", response_model=StorageOut, status_code=201)
async def create_storage(plant_id: UUID, body: StorageIn, rc: AnyAdmin) -> StorageOut:
    return await service.create_storage(rc, plant_id, body)


@router.get("/plants/{plant_id}/storage-locations", response_model=StorageList)
async def list_storage(plant_id: UUID, rc: AnyAdmin) -> StorageList:
    return await service.list_storage(rc, plant_id)


@router.patch("/storage-locations/{storage_id}", response_model=StorageOut)
async def update_storage(storage_id: UUID, body: StorageUpdate, rc: AnyAdmin) -> StorageOut:
    return await service.update_storage(rc, storage_id, body.name)


@router.delete("/storage-locations/{storage_id}", status_code=204)
async def delete_storage(storage_id: UUID, rc: AnyAdmin) -> Response:
    await service.delete_storage(rc, storage_id)
    return Response(status_code=204)


@router.get("/allowed-domains", response_model=DomainList)
async def list_domains(rc: AnyAdmin) -> DomainList:
    return await service.list_domains(rc)


@router.post("/allowed-domains", response_model=DomainOut, status_code=201)
async def add_domain(body: DomainIn, rc: AnyAdmin) -> DomainOut:
    return await service.add_domain(rc, body.domain)


@router.delete("/allowed-domains/{domain_id}", status_code=204)
async def remove_domain(domain_id: UUID, rc: AnyAdmin) -> Response:
    await service.remove_domain(rc, domain_id)
    return Response(status_code=204)
