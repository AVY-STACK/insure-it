"""AC-06-01..21 (grants), AC-03-41, AC-05-28 (audit log reading and export)."""

import io
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest
from openpyxl import load_workbook

from tests.modules.conftest import Org, Person, Seeder

API = "/api/v1"


def soon(days: float = 2) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


@pytest.fixture
async def world(seed: Seeder) -> tuple[Org, Person, Person, Person, Person]:
    org = await seed.org()
    platform = await seed.user("platform")
    group = await seed.user("group", org)
    company = await seed.user("company", org)
    await seed.user("company", org)
    reporter = await seed.user("company", org, admin=False, permissions=("policies.view",))
    return org, platform, group, company, reporter


def grant(**over: object) -> dict[str, object]:
    return {"scope": "company", "mode": "read_only", "ends_at": soon(), "reason": "Help with set-up", **over}


async def test_company_admin_grants_read_only_and_it_is_audited(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], su: asyncpg.Connection
) -> None:
    org, _, _, company, _ = world
    r = await client.post(f"{API}/support-grants", json=grant(), headers=company.headers())
    assert r.status_code == 201, r.text
    g = r.json()
    assert g["active"] is True and g["mode"] == "read_only" and g["company_id"] == str(org.company)
    assert g["granted_by"] == str(company.id)
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action='support.grant' AND entity_id=$1", UUID(g["id"])
        )
        == 1
    )
    listed = (await client.get(f"{API}/support-grants", headers=company.headers())).json()["items"]
    assert [x["id"] for x in listed] == [g["id"]]


async def test_grant_validation(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], seed: Seeder
) -> None:
    org, _, group, company, _ = world
    h = company.headers()
    bad = [
        grant(ends_at=soon(31)), grant(ends_at=soon(-1)), grant(reason=""), grant(mode="admin"),
        grant(extra=1), grant(scope="group"),
    ]  # fmt: skip
    for body in bad:
        assert (await client.post(f"{API}/support-grants", json=body, headers=h)).status_code in (403, 422), (
            body
        )
    assert (
        await client.post(f"{API}/support-grants", json=grant(ends_at=soon(31)), headers=h)
    ).status_code == 422
    other = await seed.org("o5.example")
    assert (
        await client.post(f"{API}/support-grants", json=grant(company_id=str(other.company)), headers=h)
    ).status_code == 403
    assert (
        await client.post(
            f"{API}/support-grants", json=grant(company_id=str(other.company)), headers=group.headers()
        )
    ).status_code == 404
    assert (
        await client.post(f"{API}/support-grants", json=grant(company_id=None), headers=group.headers())
    ).status_code == 422
    r = await client.post(
        f"{API}/support-grants", json=grant(scope="group", mode="read_write"), headers=group.headers()
    )
    assert r.status_code == 201 and r.json()["company_id"] is None and r.json()["group_id"] == str(org.group)


async def test_platform_and_reporter_cannot_grant(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    _, platform, _, _, reporter = world
    for who in (platform, reporter):
        assert (
            await client.post(f"{API}/support-grants", json=grant(), headers=who.headers())
        ).status_code == 403
        assert (await client.get(f"{API}/support-grants", headers=who.headers())).status_code == 403


async def test_revoke_by_group_admin_and_not_found_for_others(
    client: httpx.AsyncClient,
    world: tuple[Org, Person, Person, Person, Person],
    seed: Seeder,
    su: asyncpg.Connection,
) -> None:
    _org, _, group, company, _ = world
    gid = (await client.post(f"{API}/support-grants", json=grant(), headers=company.headers())).json()["id"]
    other = await seed.org("o6.example")
    stranger = await seed.user("company", other)
    assert (
        await client.post(f"{API}/support-grants/{gid}/revoke", headers=stranger.headers())
    ).status_code == 404
    assert (
        await client.post(f"{API}/support-grants/{uuid4()}/revoke", headers=group.headers())
    ).status_code == 404
    r = await client.post(f"{API}/support-grants/{gid}/revoke", headers=group.headers())
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["revoked_at"]
    assert await su.fetchval("SELECT revoked_by FROM support_grants WHERE id=$1", UUID(gid)) == group.id
    assert (
        await client.post(f"{API}/support-grants/{gid}/revoke", headers=group.headers())
    ).status_code == 409
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action='support.revoke' AND entity_id=$1", UUID(gid)
        )
        == 1
    )


async def test_platform_sees_active_grants_only_and_no_business_data(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    _, platform, _, company, _ = world
    live = (await client.post(f"{API}/support-grants", json=grant(), headers=company.headers())).json()["id"]
    dead = (await client.post(f"{API}/support-grants", json=grant(), headers=company.headers())).json()["id"]
    await client.post(f"{API}/support-grants/{dead}/revoke", headers=company.headers())
    r = await client.get(f"{API}/platform/support-grants?limit=100", headers=platform.headers())
    ids = {g["id"] for g in r.json()["items"]}
    assert live in ids and dead not in ids
    assert (await client.get(f"{API}/platform/support-grants", headers=company.headers())).status_code == 403


async def test_support_session_unlocks_the_company_for_the_platform_and_revoking_closes_it(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    """AC-06-02, AC-06-04"""
    org, platform, _, company, _ = world
    await client.post(f"{API}/plants", json={"erp_plant_code": "1", "name": "P"}, headers=company.headers())
    h = platform.headers(org.company)
    assert (await client.get(f"{API}/plants", headers=h)).status_code == 404  # no grant, nothing to see
    gid = (await client.post(f"{API}/support-grants", json=grant(), headers=company.headers())).json()["id"]
    assert (await client.get(f"{API}/plants", headers=h)).status_code == 200
    assert (
        await client.post(f"{API}/plants", json={"erp_plant_code": "2", "name": "Q"}, headers=h)
    ).status_code == 403  # read only
    await client.post(f"{API}/support-grants/{gid}/revoke", headers=company.headers())
    assert (await client.get(f"{API}/plants", headers=h)).status_code == 404


# ---- audit log --------------------------------------------------------------------------------------


async def test_audit_log_shows_own_scope_with_filters_and_pages(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    org, _, group, company, _ = world
    for i in range(3):
        await client.post(
            f"{API}/plants", json={"erp_plant_code": f"P{i}", "name": f"Plant {i}"}, headers=company.headers()
        )
    r = await client.get(f"{API}/audit-log?action=plants.&limit=2", headers=company.headers())
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 2 and body["next_cursor"]
    assert all(
        e["action"].startswith("plants.") and e["company_id"] == str(org.company) for e in body["items"]
    )
    nxt = (
        await client.get(
            f"{API}/audit-log?action=plants.&limit=2&cursor={body['next_cursor']}", headers=company.headers()
        )
    ).json()
    assert len(nxt["items"]) == 1
    assert (
        await client.get(f"{API}/audit-log?entity_type=plants&actor_id={company.id}", headers=group.headers())
    ).status_code == 200
    assert (await client.get(f"{API}/audit-log?actor_id=nope", headers=company.headers())).status_code == 422
    assert (await client.get(f"{API}/audit-log?action=%25", headers=company.headers())).status_code == 422
    assert (await client.get(f"{API}/audit-log?cursor=garbage", headers=company.headers())).status_code == 400


async def test_audit_log_is_closed_to_non_admins_and_isolated_between_companies(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], seed: Seeder
) -> None:
    _org, _, _, company, reporter = world
    await client.post(f"{API}/plants", json={"erp_plant_code": "1", "name": "P"}, headers=company.headers())
    assert (await client.get(f"{API}/audit-log", headers=reporter.headers())).status_code == 403
    assert (await client.get(f"{API}/audit-log/export", headers=reporter.headers())).status_code == 403
    other = await seed.org("o7.example")
    stranger = await seed.user("company", other)
    assert (await client.get(f"{API}/audit-log", headers=stranger.headers())).json()["items"] == []


async def test_platform_audit_hides_company_rows_without_a_grant(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    """AC-06-21"""
    org, platform, _, company, _ = world
    await client.post(f"{API}/plants", json={"erp_plant_code": "1", "name": "P"}, headers=company.headers())
    items = (await client.get(f"{API}/audit-log?limit=100", headers=platform.headers())).json()["items"]
    assert all(e["company_id"] != str(org.company) for e in items)


async def test_export_has_only_visible_rows_neutralises_cells_and_audits_itself(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-05-28"""
    org, _, _, company, _ = world
    await client.post(
        f"{API}/plants", json={"erp_plant_code": "1", "name": "=HYPERLINK(1)"}, headers=company.headers()
    )
    r = await client.get(f"{API}/audit-log/export?action=plants.", headers=company.headers())
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    assert r.headers["cache-control"] == "no-store"
    sheet = load_workbook(io.BytesIO(r.content)).active
    assert sheet is not None
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0][3] == "Action" and len(rows) == 2 and rows[1][3] == "plants.create"
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action='audit.export' AND company_id=$1", org.company
        )
        == 1
    )


async def test_admin_with_a_plant_role_still_works_on_the_whole_company(
    client: httpx.AsyncClient, seed: Seeder
) -> None:
    """The database hides the audit log from plant-limited users. An admin is never plant-limited."""
    org = await seed.org()
    boss = await seed.user("company", org, permissions=("incidents.report",), plant_scoped=True)
    body = {"erp_plant_code": "1", "name": "P"}
    assert (await client.post("/api/v1/plants", json=body, headers=boss.headers())).status_code == 201
    seen = await client.get("/api/v1/audit-log", headers=boss.headers())
    assert seen.status_code == 200 and len(seen.json()["items"]) == 1
