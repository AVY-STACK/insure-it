"""AC-03-01..30, AC-03-43: groups, companies, subscriptions, plants, storage, domains."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from tests.modules.conftest import CONSENT, Org, Person, Seeder

API = "/api/v1"


def admin_in(email: str = "boss@acme.example") -> dict[str, object]:
    return {"name": "Boss Person", "email": email}


@pytest.fixture
async def world(seed: Seeder, notice: None) -> tuple[Org, Person, Person, Person]:
    org = await seed.org()
    platform = await seed.user("platform")
    group = await seed.user("group", org)
    company = await seed.user("company", org)
    await seed.user("company", org)
    return org, platform, group, company


# ---- groups -----------------------------------------------------------------------------------------


async def test_platform_creates_a_group_with_its_first_admin(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], su: asyncpg.Connection
) -> None:
    _, platform, _, _ = world
    body = {
        "name": "Acme Holdings",
        "alias": "ACME01",
        "admin": admin_in("g@avy.example"),
        "consent": CONSENT,
    }
    r = await client.post(f"{API}/groups", json=body, headers=platform.headers())
    assert r.status_code == 201, r.text
    gid = UUID(r.json()["id"])
    assert r.json()["alias"] == "ACME01" and r.json()["status"] == "active"
    row = await su.fetchrow("SELECT tier, is_admin, status FROM users WHERE group_id=$1", gid)
    assert row is not None and (row["tier"], row["is_admin"], row["status"]) == ("group", True, "invited")
    assert (
        await su.fetchval("SELECT count(*) FROM audit_log WHERE action='groups.create' AND entity_id=$1", gid)
        == 1
    )


@pytest.mark.parametrize("alias", ["ABCDEFGHIJK", "ACME-01", "", "acme"])
async def test_group_alias_rules_422(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], alias: str
) -> None:
    _, platform, _, _ = world
    body = {"name": "G", "alias": alias, "admin": admin_in("x@avy.example"), "consent": CONSENT}
    assert (await client.post(f"{API}/groups", json=body, headers=platform.headers())).status_code == 422


async def test_group_alias_ten_characters_is_fine_and_duplicates_conflict(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, _, _ = world
    body = {"name": "G", "alias": "ABCDEFGHIJ", "admin": admin_in("a@avy.example"), "consent": CONSENT}
    assert (await client.post(f"{API}/groups", json=body, headers=platform.headers())).status_code == 201
    body["admin"] = admin_in("b@avy.example")
    assert (await client.post(f"{API}/groups", json=body, headers=platform.headers())).status_code == 409


async def test_group_alias_cannot_be_changed(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    org, platform, _, _ = world
    r = await client.patch(f"{API}/groups/{org.group}", json={"alias": "NEWONE"}, headers=platform.headers())
    assert r.status_code == 422


async def test_group_list_get_update_and_not_found(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    org, platform, _, _ = world
    assert any(
        g["id"] == str(org.group)
        for g in (await client.get(f"{API}/groups?limit=100", headers=platform.headers())).json()["items"]
    )
    assert (await client.get(f"{API}/groups/{org.group}", headers=platform.headers())).json()[
        "alias"
    ] == org.group_alias
    r = await client.patch(f"{API}/groups/{org.group}", json={"name": "Renamed"}, headers=platform.headers())
    assert r.status_code == 200 and r.json()["name"] == "Renamed"
    assert (await client.get(f"{API}/groups/{uuid4()}", headers=platform.headers())).status_code == 404
    assert (await client.get(f"{API}/groups?limit=0", headers=platform.headers())).status_code == 422


async def test_group_and_company_admins_cannot_manage_groups(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    org, _, group, company = world
    body = {"name": "G", "alias": "ZZ1", "admin": admin_in("z@avy.example"), "consent": CONSENT}
    for who in (group, company):
        assert (await client.post(f"{API}/groups", json=body, headers=who.headers())).status_code == 403
        assert (await client.get(f"{API}/groups", headers=who.headers())).status_code == 403
        assert (await client.get(f"{API}/groups/{org.group}", headers=who.headers())).status_code == 403


async def test_platform_overview_has_counts_and_no_business_data(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, group, _ = world
    r = await client.get(f"{API}/platform/overview", headers=platform.headers())
    assert r.status_code == 200
    assert not {"users", "claims", "policies", "names"} & set(r.json())  # counts and flags only
    assert (await client.get(f"{API}/platform/overview", headers=group.headers())).status_code == 403


# ---- companies --------------------------------------------------------------------------------------


def company_body(**over: object) -> dict[str, object]:
    return {
        "name": "Beta Foods", "alias": f"B{uuid4().hex[:8].upper()}", "allowed_domains": ["beta.example"],
        "admin": admin_in("ca@beta.example"), "consent": CONSENT, **over,
    }  # fmt: skip


async def test_company_creation_makes_four_roles_domains_and_admin(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-03-08..12"""
    org, _, group, _ = world
    r = await client.post(f"{API}/companies", json=company_body(), headers=group.headers())
    assert r.status_code == 201, r.text
    cid = UUID(r.json()["id"])
    roles = await su.fetch(
        "SELECT r.name, r.plant_scoped, count(p.*) n FROM roles r LEFT JOIN role_permissions p ON "
        "p.role_id=r.id"
        " WHERE r.company_id=$1 GROUP BY r.id",
        cid,
    )
    assert len(roles) == 4
    assert sorted(x["n"] for x in roles) == [2, 4, 6, 8]
    assert [x["name"] for x in roles if x["plant_scoped"]] == ["Plant reporter"]
    assert await su.fetchval(
        "SELECT array_agg(domain) FROM allowed_email_domains WHERE company_id=$1", cid
    ) == ["beta.example"]
    assert await su.fetchval("SELECT count(*) FROM users WHERE company_id=$1 AND is_admin", cid) == 1
    assert await su.fetchval("SELECT group_id FROM companies WHERE id=$1", cid) == org.group


async def test_company_needs_a_domain_and_valid_data(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    _, _, group, _ = world
    for body in (
        company_body(allowed_domains=[]),
        company_body(allowed_domains=["gmail.com"]),
        company_body(alias="TOOLONGALIAS1"),
        company_body(extra="x"),
        company_body(admin={"name": "x", "email": "not-an-email"}),
    ):
        assert (await client.post(f"{API}/companies", json=body, headers=group.headers())).status_code == 422


async def test_company_admin_and_platform_cannot_create_companies(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, _, company = world
    for who in (platform, company):
        assert (
            await client.post(f"{API}/companies", json=company_body(), headers=who.headers())
        ).status_code == 403


async def test_company_list_get_update_scoped_to_the_group(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], seed: Seeder
) -> None:
    org, _, group, company = world
    other = await seed.org("other.example")
    ids = [c["id"] for c in (await client.get(f"{API}/companies", headers=group.headers())).json()["items"]]
    assert ids == [str(org.company)]
    opts = (await client.get(f"{API}/group/companies", headers=group.headers())).json()
    assert [o["id"] for o in opts["items"]] == [str(org.company)] and set(opts["items"][0]) == {
        "id",
        "name",
        "alias",
    }
    assert (await client.get(f"{API}/companies/{other.company}", headers=group.headers())).status_code == 404
    r = await client.patch(
        f"{API}/companies/{org.company}", json={"name": "Renamed Co"}, headers=company.headers()
    )
    assert r.status_code == 200 and r.json()["name"] == "Renamed Co"
    assert (
        await client.patch(f"{API}/companies/{other.company}", json={"name": "x"}, headers=company.headers())
    ).status_code == 404
    assert (await client.get(f"{API}/companies/{org.company}", headers=company.headers())).status_code == 200


async def test_pause_needs_a_reason_and_only_the_group_admin(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], su: asyncpg.Connection, seed: Seeder
) -> None:
    """AC-03-16"""
    org, platform, group, company = world
    url = f"{API}/companies/{org.company}/pause"
    assert (await client.post(url, json={"reason": ""}, headers=group.headers())).status_code == 422
    assert (await client.post(url, json={}, headers=group.headers())).status_code == 422
    for who in (company, platform):
        assert (await client.post(url, json={"reason": "x"}, headers=who.headers())).status_code == 403
    other = await seed.org("o2.example")
    assert (
        await client.post(
            f"{API}/companies/{other.company}/pause", json={"reason": "x"}, headers=group.headers()
        )
    ).status_code == 404
    assert not await su.fetchval("SELECT paused FROM companies WHERE id=$1", org.company)
    r = await client.post(url, json={"reason": "Invoice dispute"}, headers=group.headers())
    assert r.status_code == 200 and r.json()["paused"] is True
    row = await su.fetchrow("SELECT paused_by, paused_at FROM companies WHERE id=$1", org.company)
    assert row is not None and row["paused_by"] == group.id and row["paused_at"] is not None
    assert (await client.post(url, json={"reason": "again"}, headers=group.headers())).status_code == 409
    # The group admin still works while the company is paused, the company admin is shut out.
    assert (await client.get(f"{API}/companies", headers=group.headers())).status_code == 200
    # D-015: the pause bites at sign-in and refresh; tests for both are in test_auth.
    r = await client.post(f"{API}/companies/{org.company}/unpause", headers=group.headers())
    assert r.status_code == 200 and r.json()["paused"] is False
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action IN ('companies.pause','companies.unpause') AND "
            "company_id=$1",
            org.company,
        )
        == 2
    )


# ---- subscriptions ----------------------------------------------------------------------------------


async def test_subscription_request_activate_and_end(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-03-17..22"""
    org, platform, group, company = world
    r = await client.post(f"{API}/companies/{org.company}/subscription-requests", headers=group.headers())
    assert r.status_code == 201 and r.json()["status"] == "requested"
    sid = r.json()["id"]
    today = date.today()
    assert (
        await client.post(
            f"{API}/subscriptions/{sid}/activate",
            json={"starts_on": today.isoformat()},
            headers=group.headers(),
        )
    ).status_code == 403
    assert (
        await client.post(
            f"{API}/subscriptions/{sid}/activate",
            json={"starts_on": today.isoformat(), "ends_on": today.isoformat()},
            headers=platform.headers(),
        )
    ).status_code == 422
    r = await client.post(
        f"{API}/subscriptions/{sid}/activate",
        json={"starts_on": today.isoformat()},
        headers=platform.headers(),
    )
    assert r.status_code == 200, r.text
    assert (
        r.json()["status"] == "active"
        and r.json()["ends_on"]
        == (
            today.replace(year=today.year + 1)
            if (today.month, today.day) != (2, 29)
            else today.replace(year=today.year + 1, day=28)
        ).isoformat()
    )
    assert await su.fetchval("SELECT approved_by FROM subscriptions WHERE id=$1", UUID(sid)) == platform.id
    assert (
        await client.post(
            f"{API}/subscriptions/{sid}/activate",
            json={"starts_on": today.isoformat()},
            headers=platform.headers(),
        )
    ).status_code == 409
    assert (await client.post(f"{API}/subscriptions/{sid}/end", headers=group.headers())).status_code == 403
    assert (await client.post(f"{API}/subscriptions/{sid}/end", headers=platform.headers())).json()[
        "status"
    ] == "ended"
    assert (
        await client.post(f"{API}/subscriptions/{sid}/end", headers=platform.headers())
    ).status_code == 409
    assert (
        await client.post(f"{API}/subscriptions/{uuid4()}/end", headers=platform.headers())
    ).status_code == 404
    assert (
        await client.post(f"{API}/companies/{org.company}/subscription-requests", headers=company.headers())
    ).status_code == 403
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE entity_id=$1 AND action LIKE 'subscriptions.%'", UUID(sid)
        )
        == 3
    )


async def test_subscription_lists_by_role_and_ending_soon_filter(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], su: asyncpg.Connection, seed: Seeder
) -> None:
    org, platform, group, company = world
    other = await seed.org("o3.example")
    await su.execute(
        "UPDATE subscriptions SET ends_on=$1 WHERE company_id=$2",
        date.today() + timedelta(days=10),
        org.company,
    )
    mine = (await client.get(f"{API}/subscriptions", headers=group.headers())).json()["items"]
    assert {s["company_id"] for s in mine} == {str(org.company)}
    soon = (
        await client.get(f"{API}/subscriptions?ending_in_days=30&limit=100", headers=platform.headers())
    ).json()["items"]
    assert str(org.company) in {s["company_id"] for s in soon} and str(other.company) not in {
        s["company_id"] for s in soon
    }
    assert (await client.get(f"{API}/subscriptions", headers=company.headers())).status_code == 403


# ---- plants and storage -----------------------------------------------------------------------------


async def test_plant_crud_and_pagination(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-03-23..29"""
    org, _, _, company = world
    h = company.headers()
    ids = []
    for i in range(3):
        r = await client.post(
            f"{API}/plants", json={"erp_plant_code": f"10{i}0", "name": f"Plant {i}"}, headers=h
        )
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    assert (
        await client.post(f"{API}/plants", json={"erp_plant_code": "1000", "name": "Dup"}, headers=h)
    ).status_code == 409
    assert (
        await client.post(f"{API}/plants", json={"erp_plant_code": "", "name": "x"}, headers=h)
    ).status_code == 422
    first = (await client.get(f"{API}/plants?limit=2", headers=h)).json()
    assert len(first["items"]) == 2 and first["next_cursor"]
    second = (await client.get(f"{API}/plants?limit=2&cursor={first['next_cursor']}", headers=h)).json()
    assert len(second["items"]) == 1 and second["next_cursor"] is None
    r = await client.patch(
        f"{API}/plants/{ids[0]}", json={"name": "Renamed", "erp_plant_code": "9"}, headers=h
    )
    assert r.status_code == 422
    r = await client.patch(f"{API}/plants/{ids[0]}", json={"name": "Renamed"}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "Renamed"
    assert (await client.delete(f"{API}/plants/{ids[1]}", headers=h)).status_code == 204
    assert (await client.get(f"{API}/plants/{ids[1]}", headers=h)).status_code == 404
    assert (await client.get(f"{API}/plants/{uuid4()}", headers=h)).status_code == 404
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE entity_type='plants' AND company_id=$1", org.company
        )
        >= 5
    )


async def test_plants_are_invisible_to_other_companies_and_closed_to_non_admins(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], seed: Seeder
) -> None:
    org, _, _, company = world
    pid = (
        await client.post(
            f"{API}/plants", json={"erp_plant_code": "1", "name": "P"}, headers=company.headers()
        )
    ).json()["id"]
    other = await seed.org("o4.example")
    stranger = await seed.user("company", other)
    h = stranger.headers()
    assert (await client.get(f"{API}/plants/{pid}", headers=h)).status_code == 404
    assert (await client.patch(f"{API}/plants/{pid}", json={"name": "x"}, headers=h)).status_code == 404
    assert (await client.delete(f"{API}/plants/{pid}", headers=h)).status_code == 404
    assert (
        await client.post(
            f"{API}/plants/{pid}/storage-locations", json={"erp_code": "S", "name": "S"}, headers=h
        )
    ).status_code == 404
    assert (await client.get(f"{API}/plants", headers=h)).json()["items"] == []
    reporter = await seed.user("company", org, admin=False, permissions=("policies.view",))
    assert (
        await client.post(
            f"{API}/plants", json={"erp_plant_code": "2", "name": "P"}, headers=reporter.headers()
        )
    ).status_code == 403


async def test_plant_create_replays_with_the_same_idempotency_key(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-03-43"""
    org, _, _, company = world
    h = {**company.headers(), "Idempotency-Key": "plant-key-0001"}
    a = await client.post(f"{API}/plants", json={"erp_plant_code": "7", "name": "Seven"}, headers=h)
    b = await client.post(f"{API}/plants", json={"erp_plant_code": "7", "name": "Seven"}, headers=h)
    assert a.status_code == b.status_code == 201 and a.json() == b.json()
    assert await su.fetchval("SELECT count(*) FROM plants WHERE company_id=$1", org.company) == 1
    c = await client.post(f"{API}/plants", json={"erp_plant_code": "8", "name": "Eight"}, headers=h)
    assert c.status_code == 422 or c.status_code == 409


async def test_storage_locations(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    _, _, _, company = world
    h = company.headers()
    pid = (await client.post(f"{API}/plants", json={"erp_plant_code": "1", "name": "P"}, headers=h)).json()[
        "id"
    ]
    r = await client.post(
        f"{API}/plants/{pid}/storage-locations", json={"erp_code": "WH1", "name": "Warehouse"}, headers=h
    )
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert (
        await client.post(
            f"{API}/plants/{pid}/storage-locations", json={"erp_code": "WH1", "name": "Dup"}, headers=h
        )
    ).status_code == 409
    assert len((await client.get(f"{API}/plants/{pid}/storage-locations", headers=h)).json()["items"]) == 1
    assert (await client.patch(f"{API}/storage-locations/{sid}", json={"name": "Main"}, headers=h)).json()[
        "name"
    ] == "Main"
    assert (await client.delete(f"{API}/storage-locations/{sid}", headers=h)).status_code == 204
    assert (
        await client.patch(f"{API}/storage-locations/{sid}", json={"name": "x"}, headers=h)
    ).status_code == 404
    assert (await client.get(f"{API}/plants/{uuid4()}/storage-locations", headers=h)).status_code == 404


# ---- allowed domains --------------------------------------------------------------------------------


async def test_allowed_domains(client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]) -> None:
    _, _, _, company = world
    h = company.headers()
    assert (
        await client.post(f"{API}/allowed-domains", json={"domain": "gmail.com"}, headers=h)
    ).status_code == 422
    assert (
        await client.post(f"{API}/allowed-domains", json={"domain": "not a domain"}, headers=h)
    ).status_code == 422
    r = await client.post(f"{API}/allowed-domains", json={"domain": "Second.Example"}, headers=h)
    assert r.status_code == 201 and r.json()["domain"] == "second.example"
    assert (
        await client.post(f"{API}/allowed-domains", json={"domain": "second.example"}, headers=h)
    ).status_code == 409
    listed = (await client.get(f"{API}/allowed-domains", headers=h)).json()["items"]
    assert {d["domain"] for d in listed} == {"acme.example", "second.example"}
    assert (await client.delete(f"{API}/allowed-domains/{r.json()['id']}", headers=h)).status_code == 204
    assert (await client.delete(f"{API}/allowed-domains/{uuid4()}", headers=h)).status_code == 404


async def test_without_any_allowed_domain_no_user_can_be_added(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person]
) -> None:
    """AC-03-31"""
    _, _, _, company = world
    for d in (await client.get(f"{API}/allowed-domains", headers=company.headers())).json()["items"]:
        assert (
            await client.delete(f"{API}/allowed-domains/{d['id']}", headers=company.headers())
        ).status_code == 204
    r = await client.post(
        f"{API}/users",
        json={"name": "A B", "email": "ab@acme.example", "consent": CONSENT},
        headers=company.headers(),
    )
    assert r.status_code == 422
