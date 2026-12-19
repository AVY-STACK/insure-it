"""STAGE-9: policies, coverage lines, premium schedule and payments, through the API on a real database."""

import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from tests.modules.conftest import Org, Person, Seeder

API = "/api/v1"
TODAY = date.today()


@dataclass
class World:
    org: Org
    admin: Person
    coordinator: Person
    finance: Person
    management: Person
    reporter: Person
    plant: UUID
    plant2: UUID
    loc: UUID
    loc2: UUID
    insurer: UUID


async def add_plant(su: asyncpg.Connection, org: Org, code: str) -> UUID:
    return cast(UUID, await su.fetchval(
        "INSERT INTO plants(group_id,company_id,erp_plant_code,name) VALUES($1,$2,$3,'Plant') RETURNING id",
        org.group, org.company, code,
    ))  # fmt: skip


async def add_loc(su: asyncpg.Connection, org: Org, plant: UUID, code: str) -> UUID:
    return cast(UUID, await su.fetchval(
        "INSERT INTO storage_locations(group_id,company_id,plant_id,erp_code,name) VALUES($1,$2,$3,$4,'L')"
        " RETURNING id",
        org.group, org.company, plant, code,
    ))  # fmt: skip


async def load_data(
    su: asyncpg.Connection, org: Org, plant: UUID, *, stock: tuple[tuple[UUID, str, str], ...] = (),
    assets: tuple[tuple[str, str], ...] = (), as_on: date | None = None,
) -> None:  # fmt: skip
    as_on = as_on or TODAY - timedelta(days=2)
    for feed, rows in (("inventory", stock), ("assets", assets)):
        if not rows:
            continue
        run = await su.fetchval(
            "INSERT INTO sync_runs(group_id,company_id,plant_id,feed,as_on_date,rows_total,rows_loaded,"
            "status)"
            " VALUES($1,$2,$3,$4,$5,$6,$6,'loaded') RETURNING id",
            org.group, org.company, plant, feed, as_on, len(rows),
        )  # fmt: skip
        for i, row in enumerate(rows):
            if feed == "inventory":
                loc, category, value = row
                await su.execute(
                    "INSERT INTO stock_valuations(group_id,company_id,plant_id,storage_location_id,category,"
                    "quantity,value,as_on_date,sync_run_id) VALUES($1,$2,$3,$4,$5,1,$6,$7,$8)",
                    org.group, org.company, plant, loc, category, Decimal(str(value)), as_on, run,
                )  # fmt: skip
            else:
                klass, value = row
                await su.execute(
                    "INSERT INTO assets(group_id,company_id,plant_id,erp_asset_no,asset_class,"
                    "acquisition_value,"
                    "book_value,as_on_date,sync_run_id) VALUES($1,$2,$3,$4,$5,$6,$6,$7,$8)",
                    org.group, org.company, plant, f"A{i}-{uuid4().hex[:6]}", klass, Decimal(str(value)),
                    as_on, run,
                )  # fmt: skip


@pytest.fixture
async def world(seed: Seeder, su: asyncpg.Connection) -> World:
    org = await seed.org()
    plant, plant2 = await add_plant(su, org, "1000"), await add_plant(su, org, "2000")
    loc, loc2 = await add_loc(su, org, plant, "S1"), await add_loc(su, org, plant2, "S2")
    view = ("policies.view",)
    return World(
        org=org,
        admin=await seed.user("company", org),
        coordinator=await seed.user(
            "company", org, admin=False, permissions=(*view, "policies.edit", "documents.upload")
        ),
        finance=await seed.user("company", org, admin=False, permissions=(*view, "premiums.record")),
        management=await seed.user("company", org, admin=False, permissions=view),
        reporter=await seed.user(
            "company", org, admin=False, permissions=view, plant_scoped=True, plants=(plant,)
        ),
        plant=plant, plant2=plant2, loc=loc, loc2=loc2,
        insurer=await su.fetchval(
            "INSERT INTO insurers(name) VALUES($1) RETURNING id", f"Insurer {uuid4().hex}"
        ),
    )  # fmt: skip


async def type_id(su: asyncpg.Connection, code: str) -> UUID:
    return cast(UUID, await su.fetchval("SELECT id FROM policy_types WHERE code=$1", code))


async def payload(su: asyncpg.Connection, w: World, code: str = "FIRE", **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "policy_no": f"P-{uuid4().hex[:8]}", "policy_type_id": str(await type_id(su, code)),
        "insurer_id": str(w.insurer), "period_from": "2026-04-01", "period_to": "2027-03-31",
        "sum_insured": "10000000.00", "premium_total": "100000.00", "premium_frequency": "annual",
    }  # fmt: skip
    body.update(over)
    return body


async def make(
    client: httpx.AsyncClient, su: asyncpg.Connection, w: World, code: str = "FIRE",
    who: Person | None = None,
    **over: Any,
) -> dict[str, Any]:  # fmt: skip
    r = await client.post(
        f"{API}/policies", json=await payload(su, w, code, **over), headers=(who or w.coordinator).headers()
    )
    assert r.status_code == 201, r.text
    return cast(dict[str, Any], r.json())


# ---- create ------------------------------------------------------------------------------------------


async def test_a_quarterly_fire_policy_gets_four_instalments_and_an_under_insured_line(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """AC-09-41."""
    w = world
    await load_data(su, w.org, w.plant, assets=(("Building", "6000000"), ("Plant", "1000000")))
    line = {"plant_id": str(w.plant), "basis": "asset", "sum_insured": "5000000.00"}
    p = await make(
        client, su, w, premium_total="100000.00", premium_frequency="quarterly", coverage=[line]
    )  # fmt: skip
    assert [i["due_date"] for i in p["instalments"]] == [
        "2026-04-01",
        "2026-07-01",
        "2026-10-01",
        "2027-01-01",
    ]
    assert sum(Decimal(i["amount"]) for i in p["instalments"]) == Decimal("100000.00")
    res = p["coverage"][0]["result"]
    assert (res["status"], Decimal(res["gap"]), Decimal(res["value"])) == (
        "under_insured", Decimal("2000000"), Decimal("7000000"),
    )  # fmt: skip
    assert (res["freshness"], res["shared"]) == ("synced", False)
    assert p["status"] == "active"
    row = await su.fetchrow(
        "SELECT action, after::text AS a FROM audit_log WHERE entity_id=$1", UUID(p["id"])
    )
    assert row is not None and row["action"] == "policies.create"
    assert json.loads(row["a"])["instalments"] == 4


async def test_blank_lines_share_the_policy_sum_insured_and_are_checked_together(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """C-02: the floater."""
    w = world
    await load_data(su, w.org, w.plant, stock=((w.loc, "RM", "600000"), (w.loc, "FG", "500000")))
    lines = [{"plant_id": str(w.plant), "basis": "stock", "stock_category": c} for c in ("RM", "FG")]
    p = await make(client, su, w, "STOCK", sum_insured="1000000.00", coverage=lines)
    results = [ln["result"] for ln in p["coverage"]]
    assert all(r["shared"] and r["status"] == "under_insured" for r in results)
    assert Decimal(results[0]["value"]) == Decimal("1100000") and Decimal(results[0]["gap"]) == Decimal(
        "100000"
    )


async def test_a_line_at_a_plant_without_data_is_no_data_and_old_data_is_stale(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    w = world
    await load_data(su, w.org, w.plant, assets=(("Building", "1000"),), as_on=TODAY - timedelta(days=60))
    lines = [
        {"plant_id": str(w.plant), "basis": "asset", "sum_insured": "1000.00"},
        {"plant_id": str(w.plant2), "basis": "asset", "sum_insured": "1000.00"},
    ]
    p = await make(client, su, w, coverage=lines)
    by_plant = {ln["plant_id"]: ln["result"] for ln in p["coverage"]}
    assert by_plant[str(w.plant)]["freshness"] == "stale" and by_plant[str(w.plant)]["days_old"] >= 59
    assert by_plant[str(w.plant)]["label"].startswith("Stale")
    assert by_plant[str(w.plant2)]["status"] == "no_data" and by_plant[str(w.plant2)]["freshness"] is None


@pytest.mark.parametrize(
    "over",
    [
        {"period_to": "2026-03-31"},
        {"period_to": "2026-04-01"},
        {"premium_total": "-1"},
        {"sum_insured": "0"},
        {"premium_frequency": "weekly"},
        {"intimation_days": 0},
        {"unknown": 1},
    ],
)
async def test_invalid_policies_are_422_with_a_field_error(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World, over: dict[str, Any]
) -> None:
    """AC-09-34."""
    r = await client.post(
        f"{API}/policies", json=await payload(su, world, **over), headers=world.coordinator.headers()
    )  # fmt: skip
    assert r.status_code == 422 and r.json()["errors"]


async def test_a_missing_insurer_is_422_and_an_unknown_one_too(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    body = await payload(su, world)
    del body["insurer_id"]
    h = world.coordinator.headers()
    r = await client.post(f"{API}/policies", json=body, headers=h)
    assert r.status_code == 422 and any("insurer_id" in e["loc"] for e in r.json()["errors"])
    body["insurer_id"] = str(uuid4())
    assert (await client.post(f"{API}/policies", json=body, headers=h)).status_code == 422


async def test_a_duplicate_policy_number_for_one_insurer_is_409(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    p = await make(client, su, world)
    body = await payload(su, world, policy_no=p["policy_no"])
    r = await client.post(f"{API}/policies", json=body, headers=world.coordinator.headers())
    assert r.status_code == 409


async def test_coverage_rules_follow_the_policy_type(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    w = world
    h = w.coordinator.headers()
    stock = {"plant_id": str(w.plant), "basis": "stock", "sum_insured": "10.00"}
    asset = {"plant_id": str(w.plant), "basis": "asset", "sum_insured": "10.00"}

    async def post(code: str, line: dict[str, Any]) -> httpx.Response:
        return await client.post(
            f"{API}/policies", json=await payload(su, w, code, coverage=[line]), headers=h
        )

    assert (await post("WC", stock)).status_code == 422  # register only: no lines
    assert (await post("STOCK", asset)).status_code == 422  # no assets feed
    assert (await post("GIP", asset)).status_code == 422
    assert (
        await post("FIRE", {**asset, "asset_class": "Building", "storage_location_id": str(w.loc)})
    ).status_code == 422
    assert (await post("FIRE", {**stock, "asset_class": "Building"})).status_code == 422
    assert (await post("FIRE", {**asset, "sum_insured": "0"})).status_code == 422  # AC-09-15
    assert (await post("GIP", {**stock, "stock_category": "RM"})).status_code == 422
    ok = await post("GIP", stock)
    assert ok.status_code == 201 and ok.json()["coverage"][0]["stock_category"] == "WIP"
    assert (
        await post("FIRE", {**stock, "storage_location_id": str(w.loc2)})
    ).status_code == 422  # not its plant
    assert (await post("FIRE", {**stock, "storage_location_id": str(w.loc)})).status_code == 201


async def test_a_plant_of_another_company_is_refused_and_nothing_is_saved(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World, seed: Seeder
) -> None:
    """AC-09-35."""
    other = await seed.org()
    foreign = await add_plant(su, other, "9000")
    body = await payload(
        su, world, coverage=[{"plant_id": str(foreign), "basis": "asset", "sum_insured": "5.00"}]
    )
    r = await client.post(f"{API}/policies", json=body, headers=world.coordinator.headers())
    assert r.status_code == 422
    assert await su.fetchval("SELECT count(*) FROM policies WHERE policy_no=$1", body["policy_no"]) == 0


async def test_the_type_and_a_foreign_coordinator_are_checked(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World, seed: Seeder
) -> None:
    other = await seed.org()
    stranger = await seed.user("company", other)
    h = world.coordinator.headers()
    assert (
        await client.post(
            f"{API}/policies", json=await payload(su, world, policy_type_id=str(uuid4())), headers=h
        )
    ).status_code == 422
    body = await payload(su, world, coordinator_user_id=str(stranger.id))
    assert (await client.post(f"{API}/policies", json=body, headers=h)).status_code == 422
    body = await payload(su, world, coordinator_user_id=str(world.coordinator.id))
    assert (await client.post(f"{API}/policies", json=body, headers=h)).status_code == 201


async def test_a_renewal_names_the_policy_it_replaces(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """C-10."""
    first = await make(client, su, world)
    second = await make(
        client,
        su,
        world,
        renewed_from_policy_id=first["id"],
        period_from="2027-04-01",
        period_to="2028-03-31",
    )
    assert second["renewed_from_policy_id"] == first["id"]
    body = await payload(su, world, renewed_from_policy_id=str(uuid4()))
    assert (
        await client.post(f"{API}/policies", json=body, headers=world.coordinator.headers())
    ).status_code == 422


# ---- who may do what ---------------------------------------------------------------------------------


async def test_only_policy_editors_create_and_edit(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World, seed: Seeder
) -> None:
    """AC-09-36."""
    w = world
    p = await make(client, su, w)
    group_admin = await seed.user("group", w.org)
    for who in (w.finance, w.management, w.reporter):
        h = who.headers()
        assert (await client.post(f"{API}/policies", json=await payload(su, w), headers=h)).status_code == 403
        assert (
            await client.patch(f"{API}/policies/{p['id']}", json={"broker": "B"}, headers=h)
        ).status_code == 403
        assert (
            await client.put(f"{API}/policies/{p['id']}/coverage", json={"lines": []}, headers=h)
        ).status_code == 403
    for who, h in (
        (w.admin, w.admin.headers()), (w.coordinator, w.coordinator.headers()),
        (group_admin, group_admin.headers(w.org.company)),
    ):  # fmt: skip
        r = await client.post(f"{API}/policies", json=await payload(su, w), headers=h)
        assert r.status_code == 201, (who.tier, r.text)


async def test_nobody_without_a_session_and_no_platform_writes(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World, seed: Seeder
) -> None:
    p = await make(client, su, world)
    assert (await client.get(f"{API}/policies")).status_code == 401
    platform = await seed.user("platform")
    h = platform.headers(world.org.company)
    # Without a support grant the company is not even visible to a platform person.
    for r in (
        await client.post(f"{API}/policies", json=await payload(su, world), headers=h),
        await client.patch(f"{API}/policies/{p['id']}", json={"broker": "B"}, headers=h),
        await client.get(f"{API}/policies", headers=h),
        await client.get(f"{API}/policies/{p['id']}", headers=h),
    ):
        assert r.status_code == 404, r.text


async def test_other_companies_and_groups_get_404(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World, seed: Seeder
) -> None:
    """AC-09-37."""
    p = await make(client, su, world)
    other = await seed.org()
    for who in (await seed.user("company", other), await seed.user("group", other)):
        h = who.headers(other.company)
        assert (await client.get(f"{API}/policies/{p['id']}", headers=h)).status_code == 404
        assert (
            await client.patch(f"{API}/policies/{p['id']}", json={"broker": "B"}, headers=h)
        ).status_code == 404
        assert (await client.get(f"{API}/policies", headers=h)).json()["items"] == []
    # a person of the same company who cannot view policies at all
    nobody = await seed.user("company", world.org, admin=False, permissions=("documents.upload",))
    assert (await client.get(f"{API}/policies", headers=nobody.headers())).status_code == 403


async def test_a_plant_restricted_reporter_sees_only_policies_and_lines_at_their_plant(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """AC-09-38."""
    w = world
    both = await make(
        client, su, w,
        coverage=[
            {"plant_id": str(w.plant), "basis": "asset", "sum_insured": "5.00"},
            {"plant_id": str(w.plant2), "basis": "asset", "sum_insured": "6.00"},
        ],
    )  # fmt: skip
    only2 = await make(
        client, su, w, coverage=[{"plant_id": str(w.plant2), "basis": "asset", "sum_insured": "5.00"}]
    )
    h = w.reporter.headers()
    listed = {i["id"]: i for i in (await client.get(f"{API}/policies", headers=h)).json()["items"]}
    assert both["id"] in listed and only2["id"] not in listed
    assert listed[both["id"]]["plant_ids"] == [str(w.plant)]
    detail = (await client.get(f"{API}/policies/{both['id']}", headers=h)).json()
    assert [ln["plant_id"] for ln in detail["coverage"]] == [str(w.plant)]
    assert (await client.get(f"{API}/policies/{only2['id']}", headers=h)).status_code == 404


# ---- list --------------------------------------------------------------------------------------------


async def test_the_list_filters_alone_and_combined_and_pages(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """AC-09-39."""
    w = world
    other_insurer = await su.fetchval(
        "INSERT INTO insurers(name) VALUES($1) RETURNING id", f"Other {uuid4().hex}"
    )
    fire = await make(
        client,
        su,
        w,
        "FIRE",
        policy_no="FIRE-ONE",
        coverage=[{"plant_id": str(w.plant), "basis": "asset", "sum_insured": "5.00"}],
    )
    stock = await make(
        client,
        su,
        w,
        "STOCK",
        insurer_id=str(other_insurer),
        status="draft",
        coverage=[{"plant_id": str(w.plant2), "basis": "stock", "sum_insured": "5.00"}],
    )
    wc = await make(client, su, w, "WC")
    h = w.admin.headers()

    async def ids(**params: Any) -> set[str]:
        r = await client.get(f"{API}/policies", params=params, headers=h)
        assert r.status_code == 200, r.text
        return {i["id"] for i in r.json()["items"]}

    all_ids = {fire["id"], stock["id"], wc["id"]}
    assert await ids() == all_ids
    assert await ids(policy_type_id=fire["policy_type_id"]) == {fire["id"]}
    assert await ids(insurer_id=str(other_insurer)) == {stock["id"]}
    assert await ids(plant_id=str(w.plant2)) == {stock["id"]}
    assert await ids(status="draft") == {stock["id"]}
    assert await ids(status="active") == {fire["id"], wc["id"]}
    assert await ids(status="active", plant_id=str(w.plant)) == {fire["id"]}
    assert await ids(status="draft", plant_id=str(w.plant)) == set()
    assert await ids(q="fire-o") == {fire["id"]}
    assert (await client.get(f"{API}/policies", params={"status": "bogus"}, headers=h)).status_code == 422
    first = (await client.get(f"{API}/policies", params={"limit": 2}, headers=h)).json()
    assert len(first["items"]) == 2 and first["next_cursor"]
    second = (
        await client.get(f"{API}/policies", params={"limit": 2, "cursor": first["next_cursor"]}, headers=h)
    ).json()
    assert len(second["items"]) == 1 and second["next_cursor"] is None
    assert {i["id"] for i in first["items"] + second["items"]} == all_ids


# ---- timelines ---------------------------------------------------------------------------------------


async def test_timeline_days_prefill_at_create_and_never_change_afterwards(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World, seed: Seeder
) -> None:
    """AC-09-31, AC-09-32."""
    w = world
    platform = await seed.user("platform")
    t = await type_id(su, "FIRE")

    async def put(days: tuple[int, int, int]) -> httpx.Response:
        return await client.put(
            f"{API}/timeline-defaults/{t}/{w.insurer}",
            json=dict(zip(("intimation_days", "document_days", "survey_days"), days, strict=True)),
            headers=platform.headers(),
        )

    assert (await put((7, 30, 15))).status_code == 200
    plain = await make(client, su, w)
    assert (plain["intimation_days"], plain["document_days"], plain["survey_days"]) == (7, 30, 15)
    saved = await make(client, su, w, intimation_days=10)
    assert (saved["intimation_days"], saved["document_days"], saved["survey_days"]) == (10, 30, 15)
    assert (await put((5, 20, 10))).status_code == 200
    again = (await client.get(f"{API}/policies/{saved['id']}", headers=w.coordinator.headers())).json()
    assert (again["intimation_days"], again["document_days"], again["survey_days"]) == (10, 30, 15)
    fresh = await make(client, su, w)
    assert fresh["intimation_days"] == 5
    other = await make(client, su, w, "STOCK")  # no default for this pair: left blank
    assert other["intimation_days"] is None


# ---- edit --------------------------------------------------------------------------------------------


async def test_a_policy_edit_is_audited_with_before_and_after_and_blank_means_unchanged(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    p = await make(client, su, world, broker="Old Broker")
    h = world.coordinator.headers()
    r = await client.patch(
        f"{API}/policies/{p['id']}", json={"broker": "New Broker", "deductible": "500.00"}, headers=h
    )
    assert r.status_code == 200 and r.json()["broker"] == "New Broker"
    row = await su.fetchrow(
        "SELECT before::text AS b, after::text AS a FROM audit_log"
        " WHERE entity_id=$1 AND action='policies.update'",
        UUID(p["id"]),
    )  # fmt: skip
    assert row is not None
    assert json.loads(row["b"])["broker"] == "Old Broker" and json.loads(row["a"])["deductible"] == "500.00"
    again = await client.patch(f"{API}/policies/{p['id']}", json={"broker": "New Broker"}, headers=h)
    assert again.status_code == 200
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE entity_id=$1 AND action='policies.update'", UUID(p["id"])
        )
        == 1
    )
    assert (
        await client.patch(f"{API}/policies/{p['id']}", json={"policy_no": None}, headers=h)
    ).status_code == 422
    assert (
        await client.patch(f"{API}/policies/{p['id']}", json={"period_to": "2026-01-01"}, headers=h)
    ).status_code == 422
    assert (
        await client.patch(f"{API}/policies/{p['id']}", json={"insurer_id": str(uuid4())}, headers=h)
    ).status_code == 422
    assert (
        await client.patch(f"{API}/policies/{uuid4()}", json={"broker": "x"}, headers=h)
    ).status_code == 404
    cancelled = await client.patch(f"{API}/policies/{p['id']}", json={"status": "cancelled"}, headers=h)
    assert cancelled.json()["status"] == "cancelled"


async def test_the_schedule_is_rebuilt_until_a_premium_is_paid(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """AC-09-29."""
    w = world
    p = await make(client, su, w, premium_frequency="quarterly")
    h = w.coordinator.headers()
    r = await client.patch(
        f"{API}/policies/{p['id']}",
        json={"premium_frequency": "monthly", "premium_total": "120000.00"},
        headers=h,
    )
    assert r.status_code == 200 and len(r.json()["instalments"]) == 12
    assert sum(Decimal(i["amount"]) for i in r.json()["instalments"]) == Decimal("120000.00")
    first = r.json()["instalments"][0]
    pay = await client.post(
        f"{API}/policies/{p['id']}/instalments/{first['id']}/payment",
        json={"paid_on": "2026-04-02", "payment_ref": "UTR1"}, headers=w.finance.headers(),
    )  # fmt: skip
    assert pay.status_code == 200
    before = (await client.get(f"{API}/policies/{p['id']}", headers=h)).json()["instalments"]
    for change in ({"premium_frequency": "annual"}, {"premium_total": "1.00"}, {"period_to": "2027-06-30"}):
        assert (await client.patch(f"{API}/policies/{p['id']}", json=change, headers=h)).status_code == 409
    after = (await client.get(f"{API}/policies/{p['id']}", headers=h)).json()["instalments"]
    assert before == after and after[0]["paid_on"] == "2026-04-02"
    ok = await client.patch(f"{API}/policies/{p['id']}", json={"broker": "Still editable"}, headers=h)
    assert ok.status_code == 200


async def test_an_unpaid_instalment_can_be_edited_with_before_and_after_in_the_audit_log(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """AC-09-28."""
    p = await make(client, su, world, premium_frequency="quarterly")
    h = world.coordinator.headers()
    inst = p["instalments"][1]
    url = f"{API}/policies/{p['id']}/instalments/{inst['id']}"
    r = await client.patch(url, json={"due_date": "2026-07-15", "amount": "30000.00"}, headers=h)
    assert r.status_code == 200 and (r.json()["due_date"], r.json()["amount"]) == ("2026-07-15", "30000.00")
    row = await su.fetchrow(
        "SELECT before::text AS b, after::text AS a FROM audit_log WHERE entity_id=$1 AND action=$2",
        UUID(inst["id"]), "policies.instalment_update",
    )  # fmt: skip
    assert row is not None
    assert (
        json.loads(row["b"])["due_date"] == inst["due_date"]
        and json.loads(row["a"])["due_date"] == "2026-07-15"
    )
    assert (await client.patch(url, json={"amount": "-1"}, headers=h)).status_code == 422
    assert (await client.patch(url, json={"amount": None}, headers=h)).status_code == 422
    assert (
        await client.patch(url, json={"amount": "1.00"}, headers=world.finance.headers())
    ).status_code == 403
    assert (
        await client.patch(
            f"{API}/policies/{p['id']}/instalments/{uuid4()}", json={"amount": "1.00"}, headers=h
        )
    ).status_code == 404
    paid = await client.post(
        url + "/payment", json={"paid_on": "2026-07-15", "payment_ref": "R"}, headers=world.finance.headers()
    )  # fmt: skip
    assert paid.status_code == 200
    assert (await client.patch(url, json={"amount": "1.00"}, headers=h)).status_code == 409


# ---- payments ----------------------------------------------------------------------------------------


async def test_finance_records_a_payment_and_the_coordinator_cannot(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    """AC-09-30."""
    w = world
    p = await make(client, su, w, premium_frequency="quarterly")
    inst = p["instalments"][1]
    url = f"{API}/policies/{p['id']}/instalments/{inst['id']}/payment"
    body = {"paid_on": "2026-07-01", "payment_ref": "UTR-123"}
    assert (await client.post(url, json=body, headers=w.coordinator.headers())).status_code == 403
    assert (await client.post(url, json=body, headers=w.management.headers())).status_code == 403
    doc = await su.fetchval(
        "INSERT INTO documents(group_id,company_id,owner_type,owner_id,file_name,s3_key,mime,size_bytes,"
        "sha256,"
        "version) VALUES($1,$2,'policy',$3,'r.pdf',$5,'application/pdf',10,$4,1) RETURNING id",
        w.org.group, w.org.company, UUID(p["id"]), b"\0" * 32,
        f"quarantine/g/{w.org.group}/c/{w.org.company}/policy/{uuid4()}",
    )  # fmt: skip
    pending = await client.post(
        url, json={**body, "receipt_document_id": str(doc)}, headers=w.finance.headers()
    )
    assert pending.status_code == 422  # a file that is not yet scanned clean cannot be a receipt
    await su.execute(
        "UPDATE documents SET scan_status = 'clean', s3_key = $2 WHERE id = $1",
        doc, f"g/{w.org.group}/c/{w.org.company}/policy/{uuid4()}",
    )  # fmt: skip
    r = await client.post(url, json={**body, "receipt_document_id": str(doc)}, headers=w.finance.headers())
    assert r.status_code == 200, r.text
    assert (r.json()["paid_on"], r.json()["payment_ref"], r.json()["receipt_document_id"]) == (
        "2026-07-01",
        "UTR-123",
        str(doc),
    )
    assert (await client.post(url, json=body, headers=w.finance.headers())).status_code == 409
    row = await su.fetchrow(
        "SELECT before::text AS b, after::text AS a FROM audit_log"
        " WHERE entity_id=$1 AND action='premiums.record'",
        UUID(inst["id"]),
    )  # fmt: skip
    assert row is not None and json.loads(row["a"])["payment_ref"] == "UTR-123"
    detail = (await client.get(f"{API}/policies/{p['id']}", headers=w.finance.headers())).json()
    assert [i["paid_on"] for i in detail["instalments"]] == [None, "2026-07-01", None, None]


async def test_payment_input_is_validated(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    w = world
    p = await make(client, su, w)
    url = f"{API}/policies/{p['id']}/instalments/{p['instalments'][0]['id']}/payment"
    h = w.finance.headers()
    assert (await client.post(url, json={"paid_on": "2026-07-01"}, headers=h)).status_code == 422
    assert (await client.post(url, json={"paid_on": "x", "payment_ref": "R"}, headers=h)).status_code == 422
    bad = {"paid_on": "2026-07-01", "payment_ref": "R", "receipt_document_id": str(uuid4())}
    assert (await client.post(url, json=bad, headers=h)).status_code == 422
    other = await make(client, su, w)
    wrong = f"{API}/policies/{other['id']}/instalments/{p['instalments'][0]['id']}/payment"
    assert (
        await client.post(wrong, json={"paid_on": "2026-07-01", "payment_ref": "R"}, headers=h)
    ).status_code == 404


# ---- coverage lines ----------------------------------------------------------------------------------


async def test_replacing_the_coverage_lines_is_audited_and_validated(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: World
) -> None:
    w = world
    p = await make(
        client, su, w, coverage=[{"plant_id": str(w.plant), "basis": "asset", "sum_insured": "5.00"}]
    )
    h = w.coordinator.headers()
    new = [
        {"plant_id": str(w.plant2), "basis": "asset", "asset_class": "Building", "sum_insured": "7.00"},
        {
            "plant_id": str(w.plant),
            "basis": "stock",
            "storage_location_id": str(w.loc),
            "stock_category": "FG",
        },
    ]
    r = await client.put(f"{API}/policies/{p['id']}/coverage", json={"lines": new}, headers=h)
    assert r.status_code == 200 and len(r.json()["coverage"]) == 2
    row = await su.fetchrow(
        "SELECT before::text AS b, after::text AS a FROM audit_log WHERE entity_id=$1 AND action=$2",
        UUID(p["id"]), "policies.coverage_replace",
    )  # fmt: skip
    assert (
        row is not None
        and len(json.loads(row["b"])["coverage"]) == 1
        and len(json.loads(row["a"])["coverage"]) == 2
    )
    assert (
        await su.fetchval(
            "SELECT count(*) FROM policy_coverage WHERE policy_id=$1 AND deleted_at IS NULL", UUID(p["id"])
        )
        == 2
    )
    bad = [{"plant_id": str(w.plant), "basis": "asset", "sum_insured": "-1"}]
    assert (
        await client.put(f"{API}/policies/{p['id']}/coverage", json={"lines": bad}, headers=h)
    ).status_code == 422
    assert (
        await client.put(f"{API}/policies/{uuid4()}/coverage", json={"lines": []}, headers=h)
    ).status_code == 404
    cleared = await client.put(f"{API}/policies/{p['id']}/coverage", json={"lines": []}, headers=h)
    assert cleared.status_code == 200 and cleared.json()["coverage"] == []
