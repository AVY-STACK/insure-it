"""The request dependency: token, database-loaded user and permissions, TenantContext, one transaction.

Every route declares how it is guarded, by using one of the guards below as a dependency:

    public()                      no sign-in (sign-in itself, health-like routes, link-based routes)
    signed_in()                   any signed-in user acting on their own data (/me, notifications)
    permission("policies.view")   a company-tier user whose roles grant it (admins hold the whole catalogue)
    admin("company", "group")     an admin of one of the tiers
    platform()                    a platform-tier user (the platform tier has no company permissions)

tests/core/test_route_guards.py walks every registered route and fails when one has no guard.
RLS enforces tier, company, plant and admin rights, but not role permissions: for those, this declaration is
the only check.

The token only names the user and the session. Status, tier, scope, roles and plants are read from the
database on every request. A Group Admin's or a support session's company comes from X-Company-Id, checked
against the database, and is honoured for those tiers only.
"""

import functools
import inspect
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import Literal, cast
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit
from app.core.context import TenantContext, Tier, apply_context
from app.core.db import tenant_session
from app.core.errors import Problem
from app.core.idempotency import KeyReused, StoredResponse, fingerprint, parse_key
from app.core.jsontypes import JsonObject, JsonValue
from app.core.mail import MailSender
from app.core.ratelimit import RateLimiter
from app.core.stores import PgIdempotencyStore
from app.core.tokens import TokenError, TokenType, verify_token

ALL_PERMISSIONS = frozenset(
    {
        "policies.view", "policies.edit", "premiums.record", "documents.upload", "incidents.report",
        "incidents.review", "claims.work", "claims.email", "claims.approve_submission",
        "claims.confirm_settlement", "data.upload", "reports.view",
    }
)  # fmt: skip
SupportMode = Literal["read_only", "read_write"]
log = logging.getLogger("app.session")
MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
COMPANY_HEADER = "x-company-id"
_ANON = TenantContext(user_id=None, tier=None)


@dataclass(frozen=True, slots=True)
class Rule:
    kind: Literal["public", "signed_in", "permission", "admin", "platform"]
    permission: str | None = None
    tiers: tuple[Tier, ...] = ()


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    session_id: UUID
    tier: Tier
    group_id: UUID | None
    company_id: UUID | None  # the person's own company (company tier)
    is_admin: bool
    permissions: frozenset[str]


@dataclass(frozen=True, slots=True)
class ClientInfo:
    ip: str | None
    request_id: UUID
    origin: str | None


@dataclass
class RequestContext:
    session: AsyncSession
    ctx: TenantContext
    principal: Principal
    company_id: UUID | None  # the company whose data this request works on
    support_mode: SupportMode | None = None
    idempotency: tuple[str, bytes] | None = field(default=None, repr=False)
    mailer: MailSender | None = None
    after_commit: list[Callable[[], Awaitable[None]]] = field(default_factory=list, repr=False)

    def sender(self) -> MailSender:
        if self.mailer is None:
            raise RuntimeError("no mail sender configured")
        return self.mailer

    def require_company(self) -> UUID:
        if self.company_id is None:
            raise Problem(400, "company_required", "Choose a company first (X-Company-Id).")
        return self.company_id

    async def audit(
        self,
        action: str,
        entity_type: str,
        entity_id: UUID | None = None,
        *,
        before: dict[str, JsonValue] | None = None,
        after: dict[str, JsonValue] | None = None,
        company_id: UUID | None = None,
        group_id: UUID | None = None,
    ) -> None:
        await write_audit(
            self.session,
            self.ctx,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before=before,
            after=after,
            company_id=company_id,
            group_id=group_id,
        )


class Replay(Exception):
    def __init__(self, response: StoredResponse) -> None:
        super().__init__("replay")
        self.response = response


def client_info(request: Request) -> ClientInfo:
    rid = getattr(request.state, "request_id", None)
    return ClientInfo(
        ip=request.client.host if request.client else None,
        request_id=UUID(rid) if isinstance(rid, str) else UUID(int=0),
        origin=request.headers.get("origin"),
    )


class PublicGuard:
    def __init__(self) -> None:
        self.access = Rule("public")

    async def __call__(self, request: Request) -> ClientInfo:
        return client_info(request)


def _unauthenticated() -> Problem:
    return Problem(401, "not_authenticated", "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})


def _bearer(request: Request, expected: TokenType = "access") -> tuple[UUID, UUID]:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthenticated()
    try:
        claims = verify_token(token, expected)
    except TokenError as exc:
        raise _unauthenticated() from exc
    return claims.user_id, claims.session_id


async def _load(session: AsyncSession, ctx: TenantContext) -> tuple[frozenset[str], tuple[UUID, ...] | None]:
    """Permissions from roles, and the plant restriction (only when every role is plant-scoped)."""
    rows = (
        await session.execute(
            text(
                "SELECT rp.permission_code AS code, r.plant_scoped AS scoped FROM user_roles ur"
                " JOIN roles r ON r.id = ur.role_id AND r.deleted_at IS NULL"
                " LEFT JOIN role_permissions rp ON rp.role_id = r.id AND rp.deleted_at IS NULL"
                " WHERE ur.user_id = :u AND ur.deleted_at IS NULL"
            ),
            {"u": ctx.user_id},
        )
    ).all()
    codes = frozenset(r.code for r in rows if r.code)
    if not rows:
        return codes, None
    if all(r.scoped for r in rows):
        plants = (
            await session.execute(
                text("SELECT plant_id FROM user_plants WHERE user_id = :u AND deleted_at IS NULL"),
                {"u": ctx.user_id},
            )
        ).all()
        return codes, tuple(p.plant_id for p in plants)
    return codes, None


async def _choose_company(
    session: AsyncSession, ctx: TenantContext, raw: str | None
) -> tuple[UUID | None, SupportMode | None]:
    """X-Company-Id for group admins and platform users. Anything outside their scope is a 404."""
    if ctx.tier == "company" or ctx.tier is None:
        return ctx.company_id, None
    if raw is None or not raw.strip():
        return None, None
    try:
        chosen = UUID(raw.strip())
    except ValueError as exc:
        raise Problem(400, "invalid_company", "X-Company-Id is not valid.") from exc
    if ctx.tier == "group":
        found = (
            await session.execute(
                text("SELECT 1 FROM companies WHERE id = :c AND group_id = :g AND deleted_at IS NULL"),
                {"c": chosen, "g": ctx.group_id},
            )
        ).first()
        if found is None:
            raise Problem(404, "not_found", "Not found.")
        return chosen, None
    readable = (await session.execute(text("SELECT fn_can_read_company(:c)"), {"c": chosen})).scalar_one()
    if not readable:
        raise Problem(404, "not_found", "Not found.")
    writable = (await session.execute(text("SELECT fn_can_write_company(:c)"), {"c": chosen})).scalar_one()
    return chosen, "read_write" if writable else "read_only"


class Guard:
    def __init__(self, rule: Rule) -> None:
        self.access = rule

    async def __call__(self, request: Request) -> AsyncIterator[RequestContext]:
        user_id, session_id = _bearer(request)
        info = client_info(request)
        async with tenant_session(_ANON) as anon:
            row = (await anon.execute(text("SELECT * FROM fn_auth_user(:u)"), {"u": user_id})).one_or_none()
        if row is None or row.status != "active":
            raise _unauthenticated()
        tier = cast(Tier, row.tier)
        ctx = TenantContext(
            user_id,
            tier,
            row.group_id,
            row.company_id,
            plant_ids=None,
            request_id=info.request_id,
            ip=info.ip,
            is_admin=bool(row.is_admin),
        )
        async with tenant_session(ctx) as session:
            alive = (
                await session.execute(
                    text("SELECT 1 FROM refresh_tokens WHERE family_id = :f AND revoked_at IS NULL LIMIT 1"),
                    {"f": session_id},
                )
            ).first()
            if alive is None:
                raise _unauthenticated()
            codes, plants = await _load(session, ctx)
            if plants is not None and not row.is_admin:  # an admin works on the whole company
                ctx = replace(ctx, plant_ids=plants)
                await apply_context(session, ctx)
            company_id, support_mode = await _choose_company(
                session, ctx, request.headers.get(COMPANY_HEADER)
            )
            if company_id != ctx.company_id:
                ctx = replace(ctx, company_id=company_id)
                await apply_context(session, ctx)
            is_admin = bool(row.is_admin)
            permissions = ALL_PERMISSIONS if is_admin and tier in ("group", "company") else codes
            principal = Principal(
                user_id, session_id, tier, row.group_id, row.company_id, is_admin, permissions
            )
            self._authorise(principal)
            rc = RequestContext(session, ctx, principal, company_id, support_mode)
            rc.mailer = mailer_of(request)
            await self._idempotency(request, rc)
            done = rc
            yield rc
        # Committed. Mail and other effects of a change go out only now, and a failure here is only logged.
        for effect in done.after_commit:
            try:
                await effect()
            except Exception as exc:
                log.error("after_commit_failed", extra={"error_type": type(exc).__name__})

    def _authorise(self, p: Principal) -> None:
        rule = self.access
        denied = Problem(403, "forbidden", "You do not have access to this.")
        if rule.kind == "permission" and (p.tier == "platform" or rule.permission not in p.permissions):
            raise denied
        if rule.kind == "admin" and not (p.is_admin and p.tier in rule.tiers):
            raise denied
        if rule.kind == "platform" and p.tier != "platform":
            raise denied

    @staticmethod
    async def _idempotency(request: Request, rc: RequestContext) -> None:
        if request.method not in MUTATING:
            return
        key = parse_key(request.headers.get("idempotency-key"))
        if key is None:
            return
        # The same key must mean the same request: path, query and the company the call is made for all count.
        target = f"{request.url.path}?{request.url.query}#{request.headers.get('x-company-id', '')}"
        fp = fingerprint(request.method, target, await request.body())
        try:
            replay = await PgIdempotencyStore(rc.session).claim(rc.principal.user_id, key, fp)
        except KeyReused as exc:
            raise Problem(
                422, "idempotency_key_reused", "This Idempotency-Key was used for a different request."
            ) from exc
        if replay is not None:
            raise Replay(replay)
        rc.idempotency = (key, fp)


def public() -> PublicGuard:
    return PublicGuard()


def signed_in() -> Guard:
    return Guard(Rule("signed_in"))


def permission(code: str) -> Guard:
    if code not in ALL_PERMISSIONS:
        raise ValueError(f"unknown permission {code}")
    return Guard(Rule("permission", permission=code))


def admin(*tiers: Tier) -> Guard:
    return Guard(Rule("admin", tiers=tiers))


def platform() -> Guard:
    return Guard(Rule("platform"))


class MfaGuard:
    """Routes that accept only the step-one token (mfa_pending), or a password_change challenge."""

    def __init__(self, typ: TokenType) -> None:
        self.access = Rule("public")
        self.typ = typ

    async def __call__(self, request: Request) -> tuple[UUID, UUID]:
        return _bearer(request, self.typ)


# --- idempotent replay of stored responses ----------------------------------------------------------


def _remember(fn: Callable[..., Awaitable[object]], status: int) -> Callable[..., Awaitable[object]]:
    @functools.wraps(fn)
    async def wrapper(*args: object, **kwargs: object) -> object:
        result = await fn(*args, **kwargs)
        rc = next((v for v in kwargs.values() if isinstance(v, RequestContext)), None)
        if rc is not None and rc.idempotency is not None and not isinstance(result, Response):
            body = jsonable_encoder(result)
            stored: JsonObject = body if isinstance(body, dict) else {}
            key, _ = rc.idempotency
            await PgIdempotencyStore(rc.session).save(
                rc.principal.user_id, key, StoredResponse(status, stored)
            )
        return result

    return wrapper


class ApiRoute(APIRoute):
    """Mutating endpoints save their response under the Idempotency-Key, in the same transaction."""

    def __init__(self, path: str, endpoint: Callable[..., object], **kwargs: object) -> None:
        methods = {str(m).upper() for m in cast(set[str], kwargs.get("methods") or ())}
        status = cast("int | None", kwargs.get("status_code")) or 200
        if methods & MUTATING and inspect.iscoroutinefunction(endpoint):
            endpoint = _remember(cast("Callable[..., Awaitable[object]]", endpoint), status)
        super().__init__(path, endpoint, **kwargs)  # type: ignore[arg-type]


async def _replay_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, Replay)  # noqa: S101  # nosec B101
    stored = exc.response
    headers = {"Idempotent-Replay": "true"}
    if stored.status_code == 204:
        return Response(status_code=204, headers=headers)
    return JSONResponse(stored.body, status_code=stored.status_code, headers=headers)


def install_session_handlers(app: FastAPI) -> None:
    app.add_exception_handler(Replay, _replay_handler)


def limiter_of(request: Request) -> RateLimiter:
    return cast(RateLimiter, request.app.state.limiter)


def mailer_of(request: Request) -> MailSender:
    return cast(MailSender, request.app.state.mailer)
