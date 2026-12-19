"""People, roles and permissions. The three user families (company, group, platform) share one service."""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.core.session import ApiRoute, Guard, RequestContext, admin, signed_in
from app.modules.common import CursorParam, Limit
from app.modules.users import service
from app.modules.users.schemas import (
    IdList,
    PermissionList,
    RoleIn,
    RoleList,
    RoleOut,
    RoleUpdate,
    UserCreate,
    UserOut,
    UserPage,
    UserUpdate,
)
from app.modules.users.service import Scope

router = APIRouter(tags=["users"], route_class=ApiRoute)
Resolver = Callable[[RequestContext], Awaitable[Scope]]


async def _company(rc: RequestContext) -> Scope:
    return await service.company_scope(rc)


async def _group(rc: RequestContext) -> Scope:
    return service.group_scope(rc)


async def _platform(rc: RequestContext) -> Scope:
    return service.platform_scope()


def _user_routes(prefix: str, guard: Guard, resolve: Resolver) -> None:
    Ctx = Annotated[RequestContext, Depends(guard, scope="function")]

    @router.get(prefix, response_model=UserPage)
    async def list_users(
        rc: Ctx, limit: Limit = 25, cursor: CursorParam = None, status: str | None = None,
        email: str | None = None, deleted: bool = False,
    ) -> UserPage:  # fmt: skip
        return await service.list_users(rc, await resolve(rc), limit, cursor, status, email, deleted)

    @router.post(prefix, response_model=UserOut, status_code=201)
    async def create_user(body: UserCreate, rc: Ctx) -> UserOut:
        scope = await resolve(rc)
        return await service.create_user(rc, scope, body, await service.scope_label(rc, scope))

    @router.get(prefix + "/{user_id}", response_model=UserOut)
    async def get_user(user_id: UUID, rc: Ctx) -> UserOut:
        return await service.get_user(rc, await resolve(rc), user_id)

    @router.patch(prefix + "/{user_id}", response_model=UserOut)
    async def update_user(user_id: UUID, body: UserUpdate, rc: Ctx) -> UserOut:
        return await service.update_user(rc, await resolve(rc), user_id, body)

    @router.post(prefix + "/{user_id}/deactivate", response_model=UserOut)
    async def deactivate(user_id: UUID, rc: Ctx) -> UserOut:
        return await service.set_status(rc, await resolve(rc), user_id, "inactive")

    @router.post(prefix + "/{user_id}/reactivate", response_model=UserOut)
    async def reactivate(user_id: UUID, rc: Ctx) -> UserOut:
        return await service.set_status(rc, await resolve(rc), user_id, "active")

    @router.delete(prefix + "/{user_id}", status_code=204)
    async def delete_user(user_id: UUID, rc: Ctx) -> Response:
        await service.delete_user(rc, await resolve(rc), user_id)
        return Response(status_code=204)

    @router.post(prefix + "/{user_id}/restore", response_model=UserOut)
    async def restore_user(user_id: UUID, rc: Ctx) -> UserOut:
        return await service.restore_user(rc, await resolve(rc), user_id)

    @router.post(prefix + "/{user_id}/resend-invite", status_code=204)
    async def resend_invite(user_id: UUID, rc: Ctx) -> Response:
        scope = await resolve(rc)
        await service.resend_invite(rc, scope, user_id, await service.scope_label(rc, scope))
        return Response(status_code=204)


_user_routes("/users", admin("company", "group", "platform"), _company)
_user_routes("/group/users", admin("group"), _group)
_user_routes("/platform/users", admin("platform"), _platform)

CompanyAdmin = Annotated[RequestContext, Depends(admin("company", "group", "platform"), scope="function")]
Anyone = Annotated[RequestContext, Depends(signed_in(), scope="function")]


@router.put("/users/{user_id}/roles", response_model=UserOut)
async def set_roles(user_id: UUID, body: IdList, rc: CompanyAdmin) -> UserOut:
    return await service.set_roles(rc, await service.company_scope(rc), user_id, body.ids)


@router.put("/users/{user_id}/plants", response_model=UserOut)
async def set_plants(user_id: UUID, body: IdList, rc: CompanyAdmin) -> UserOut:
    return await service.set_plants(rc, await service.company_scope(rc), user_id, body.ids)


@router.get("/permissions", response_model=PermissionList)
async def permissions(rc: Anyone) -> PermissionList:
    return await service.permissions(rc)


@router.get("/roles", response_model=RoleList)
async def list_roles(rc: CompanyAdmin) -> RoleList:
    return await service.list_roles(rc, (await service.company_scope(rc)).company_id or rc.require_company())


@router.post("/roles", response_model=RoleOut, status_code=201)
async def create_role(body: RoleIn, rc: CompanyAdmin) -> RoleOut:
    return await service.create_role(rc, await service.company_scope(rc), body)


@router.get("/roles/{role_id}", response_model=RoleOut)
async def get_role(role_id: UUID, rc: CompanyAdmin) -> RoleOut:
    return await service.get_role(rc, rc.require_company(), role_id)


@router.patch("/roles/{role_id}", response_model=RoleOut)
async def update_role(role_id: UUID, body: RoleUpdate, rc: CompanyAdmin) -> RoleOut:
    return await service.update_role(rc, await service.company_scope(rc), role_id, body)


@router.delete("/roles/{role_id}", status_code=204)
async def delete_role(role_id: UUID, rc: CompanyAdmin) -> Response:
    await service.delete_role(rc, await service.company_scope(rc), role_id)
    return Response(status_code=204)
