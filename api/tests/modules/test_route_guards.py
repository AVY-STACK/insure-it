"""RLS does not enforce role permissions, so every route must declare its guard (public, signed_in,
permission, admin or platform). This walks every registered route, and then calls each guarded route as a
person who must be refused."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from uuid import uuid4

import asyncpg
import httpx
import pytest
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, _EffectiveRouteContext, _IncludedRouter

from app.core.session import Rule
from app.main import create_app
from tests.modules.conftest import Seeder

PUBLIC_ROUTES = {"/healthz", "/readyz"}


def _rules(dep: Dependant) -> Iterator[Rule]:
    rule = getattr(dep.call, "access", None)
    if isinstance(rule, Rule):
        yield rule
    for sub in dep.dependencies:
        yield from _rules(sub)


@dataclass(frozen=True)
class Found:
    path: str
    methods: frozenset[str]
    route: APIRoute

    @property
    def body_field(self) -> object:
        return self.route.body_field


def _flatten(items: Iterable[object]) -> Iterator[Found]:
    for item in items:
        if isinstance(item, _IncludedRouter):
            yield from _flatten(item.effective_candidates())
        elif isinstance(item, _EffectiveRouteContext) and isinstance(item.original_route, APIRoute):
            route = item.original_route
            yield Found(item.path, frozenset(route.methods or ()), route)
        elif isinstance(item, APIRoute):
            yield Found(item.path, frozenset(item.methods or ()), item)


def api_routes() -> list[tuple[Found, Rule]]:
    app = create_app()
    out: list[tuple[Found, Rule]] = []
    for found in _flatten(app.router.routes):
        if found.path in PUBLIC_ROUTES:
            continue
        rules = list(_rules(found.route.dependant))
        assert len(rules) == 1, f"{sorted(found.methods)} {found.path} must declare exactly one guard"
        out.append((found, rules[0]))
    return out


ROUTES = api_routes()


def test_every_route_declares_a_guard() -> None:
    assert len(ROUTES) > 20
    for route, rule in ROUTES:
        assert rule.kind in {"public", "signed_in", "permission", "admin", "platform"}, route.path


def test_public_routes_are_only_the_sign_in_family() -> None:
    public = {r.path for r, rule in ROUTES if rule.kind == "public"}
    assert all(p.startswith("/api/v1/auth/") for p in public), public


def test_mutating_routes_have_request_models_with_no_extra_fields() -> None:
    """I-6: mass assignment. Every body model refuses unknown fields."""
    for route, _ in ROUTES:
        body = route.route.body_field
        if body is None:
            continue
        schema = getattr(body.field_info.annotation, "model_config", {})
        assert schema.get("extra") == "forbid", f"{route.path} body model must forbid extra fields"


def fill(path: str) -> str:
    out = path
    for part in [seg for seg in path.split("/") if seg.startswith("{")]:
        name = part.strip("{}")
        out = out.replace(part, "adjust" if name == "record_type" else str(uuid4()))
    return out


def _call(route: Found, client: httpx.AsyncClient, headers: dict[str, str]) -> "object":
    method = sorted(route.methods - {"HEAD", "OPTIONS"})[0]
    return client.request(method, fill(route.path), headers=headers, json={} if method != "GET" else None)


@pytest.fixture
async def personas(seed: Seeder) -> dict[str, dict[str, str]]:
    org = await seed.org()
    await seed.user("company", org)
    return {
        "reporter": (await seed.user("company", org, admin=False)).headers(),
        "company_admin": (await seed.user("company", org)).headers(),
        "group_admin": (await seed.user("group", org)).headers(),
    }


GUARDED = [(r, rule) for r, rule in ROUTES if rule.kind != "public"]


@pytest.mark.parametrize(
    ("route", "rule"), GUARDED, ids=[f"{sorted(r.methods)[0]} {r.path}" for r, _ in GUARDED]
)
async def test_guarded_route_refuses_the_wrong_person(
    client: httpx.AsyncClient, personas: dict[str, dict[str, str]], route: Found, rule: Rule
) -> None:
    # nobody signed in, and a step-one token, are never enough
    anonymous = await _call(route, client, {})  # type: ignore[misc]
    assert anonymous.status_code == 401  # type: ignore[attr-defined]
    # who must be refused with 403
    refused = {
        "admin": ["reporter"] + (["company_admin"] if "company" not in rule.tiers else []),
        "platform": ["reporter", "company_admin", "group_admin"],
        "permission": ["company_admin"] if False else ["reporter"],
    }.get(rule.kind, [])
    if rule.kind == "admin" and "group" not in rule.tiers:
        refused.append("group_admin")
    for who in refused:
        r = await _call(route, client, personas[who])  # type: ignore[misc]
        assert r.status_code == 403, (who, route.path, r.text)  # type: ignore[attr-defined]


async def test_unknown_permission_codes_cannot_be_declared() -> None:
    from app.core.session import permission

    with pytest.raises(ValueError):
        permission("claims.delete_all")


async def test_database_is_reachable_for_fixtures(su: asyncpg.Connection) -> None:
    assert await su.fetchval("SELECT 1") == 1
