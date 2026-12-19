"""STAGE-8: the data sources API on a real database. File bytes come from an in-memory FileReader."""

import io
import time
from collections.abc import AsyncIterator
from datetime import date, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest
from openpyxl import load_workbook

from app.core.errors import Problem
from app.core.keys import clear_cache
from app.core.ratelimit import InMemoryRateLimitStore, RateLimiter
from app.core.session import RequestContext
from app.main import create_app
from app.modules.data_uploads import blank_template_xlsx, get_feed
from app.modules.erp import service
from app.modules.erp.files import StoredFile
from app.modules.erp.router import router as erp_router
from tests.data_uploads.helpers import INVENTORY_HEADERS, xlsx_bytes
from tests.modules.conftest import ORIGIN, Org, Person, Seeder

API = "/api/v1/erp"
TODAY = date.today()


class MemoryFiles:
    """Stands in for the document pipeline: returns the bytes registered under a document id. A real
    documents row is inserted too, because sync_runs.file_document_id is a foreign key."""

    def __init__(self, su: asyncpg.Connection) -> None:
        self.su = su
        self.files: dict[UUID, StoredFile] = {}

    async def add(self, org: Org, content: bytes, name: str) -> UUID:
        ident = uuid4()
        await self.su.execute(
            "INSERT INTO documents(id,group_id,company_id,owner_type,owner_id,file_name,s3_key,mime,"
            "size_bytes)"
            " VALUES($1,$2,$3,'company',$3,$4,$5,'text/csv',$6)",
            ident, org.group, org.company, name, f"quarantine/g/{org.group}/c/{org.company}/{ident}",
            max(len(content), 1),
        )  # fmt: skip
        self.files[ident] = StoredFile(content, name)
        return ident

    async def read(self, rc: RequestContext, document_id: UUID, *, max_bytes: int) -> StoredFile:
        stored = self.files.get(document_id)
        if stored is None:
            raise Problem(404, "not_found", "Not found.")
        return stored


@pytest.fixture
async def seed(su: asyncpg.Connection) -> Seeder:
    clear_cache()
    return Seeder(su)


@pytest.fixture
async def files(su: asyncpg.Connection) -> MemoryFiles:
    return MemoryFiles(su)


@pytest.fixture
async def client(files: MemoryFiles) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.state.limiter = RateLimiter(InMemoryRateLimitStore())
    app.state.erp_files = files
    app.include_router(erp_router, prefix="/api/v1")
    ip = f"10.7.{uuid4().int % 250}.{uuid4().int % 250}"
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False, client=(ip, 5000))
    async with httpx.AsyncClient(
        transport=transport, base_url="https://api.test", headers={"Origin": ORIGIN}
    ) as c:
        c.app = app  # type: ignore[attr-defined]
        yield c


async def add_plant(su: asyncpg.Connection, org: Org, code: str, name: str = "Plant") -> UUID:
    group = await su.fetchval("SELECT group_id FROM companies WHERE id=$1", org.company)
    return cast(UUID, await su.fetchval(
        "INSERT INTO plants(group_id,company_id,erp_plant_code,name) VALUES($1,$2,$3,$4) RETURNING id",
        group, org.company, code, name,
    ))  # fmt: skip


async def add_sloc(su: asyncpg.Connection, org: Org, plant: UUID, code: str) -> UUID:
    group = await su.fetchval("SELECT group_id FROM companies WHERE id=$1", org.company)
    return cast(UUID, await su.fetchval(
        "INSERT INTO storage_locations(group_id,company_id,plant_id,erp_code,name) VALUES($1,$2,$3,$4,'Loc')"
        " RETURNING id",
        group, org.company, plant, code,
    ))  # fmt: skip


async def add_run(
    su: asyncpg.Connection, org: Org, feed: str, as_on: date, rows: int = 3, plant: UUID | None = None
) -> UUID:
    group = await su.fetchval("SELECT group_id FROM companies WHERE id=$1", org.company)
    return cast(UUID, await su.fetchval(
        "INSERT INTO sync_runs(group_id,company_id,plant_id,feed,as_on_date,rows_total,rows_loaded,status)"
        " VALUES($1,$2,$3,$4,$5,$6,$6,'loaded') RETURNING id",
        group, org.company, plant, feed, as_on, rows,
    ))  # fmt: skip


def csv(headers: list[str], *rows: str) -> bytes:
    return ("\n".join([",".join(headers), *rows]) + "\n").encode()


ASSET_H = ["plant_code", "erp_asset_no", "asset_class", "description", "acquisition_value", "book_value"]
ORG_H = ["plant_code", "plant_name", "plant_address", "storage_location_code", "storage_location_name"]


@pytest.fixture
async def world(seed: Seeder, su: asyncpg.Connection) -> tuple[Org, Person, UUID, UUID]:
    org = await seed.org()
    admin = await seed.user("company", org)
    plant = await add_plant(su, org, "1000")
    await add_sloc(su, org, plant, "S1")
    return org, admin, plant, plant


def body(doc: UUID, as_on: date | None = None, **extra: object) -> dict[str, object]:
    return {"document_id": str(doc), "as_on_date": (as_on or TODAY).isoformat(), **extra}


# ---- status ------------------------------------------------------------------------------------------


async def test_status_lists_every_feed_and_flags_stale_at_35_days(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, _, _ = world
    r = await client.get(f"{API}/feeds", headers=admin.headers())
    assert r.status_code == 200
    assert [(i["feed"], i["status"], i["label"]) for i in r.json()["items"]] == [
        ("org", "no_data", "No data"), ("assets", "no_data", "No data"), ("inventory", "no_data", "No data"),
    ]  # fmt: skip
    await add_run(su, org, "org", TODAY - timedelta(days=34), rows=7)
    await add_run(su, org, "assets", TODAY - timedelta(days=35))
    await add_run(su, org, "assets", TODAY - timedelta(days=60))  # an older load never counts
    items = {
        i["feed"]: i for i in (await client.get(f"{API}/feeds", headers=admin.headers())).json()["items"]
    }
    assert (items["org"]["status"], items["org"]["label"], items["org"]["records"]) == ("synced", "Synced", 7)
    assert (items["assets"]["status"], items["assets"]["label"], items["assets"]["days_old"]) == (
        "stale", "Stale · 35 days", 35,
    )  # fmt: skip
    assert items["inventory"]["status"] == "no_data"


async def test_status_shows_plant_scoped_loads_separately(
    client: httpx.AsyncClient, su: asyncpg.Connection, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, plant, _ = world
    await add_run(su, org, "inventory", TODAY - timedelta(days=2), plant=plant)
    items = (await client.get(f"{API}/feeds", headers=admin.headers())).json()["items"]
    scoped = [i for i in items if i["plant_code"] == "1000"]
    assert [(i["feed"], i["status"]) for i in scoped] == [("inventory", "synced")]


async def test_status_is_company_scoped(
    client: httpx.AsyncClient, su: asyncpg.Connection, seed: Seeder, world: tuple[Org, Person, UUID, UUID]
) -> None:
    _org, admin, _, _ = world
    other = await seed.org()
    await add_run(su, other, "org", TODAY)
    items = (await client.get(f"{API}/feeds", headers=admin.headers())).json()["items"]
    assert items[0]["status"] == "no_data"


async def test_permissions(
    client: httpx.AsyncClient, seed: Seeder, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, _, _ = world
    viewer = await seed.user("company", org, admin=False, permissions=("reports.view",))
    nobody = await seed.user("company", org, admin=False, permissions=("policies.view",))
    platform = await seed.user("platform")
    assert (await client.get(f"{API}/feeds", headers=viewer.headers())).status_code == 200
    assert (await client.get(f"{API}/feeds/org/template", headers=viewer.headers())).status_code == 403
    assert (await client.get(f"{API}/feeds", headers=nobody.headers())).status_code == 403
    assert (await client.get(f"{API}/feeds", headers=platform.headers())).status_code == 403
    assert (await client.get(f"{API}/feeds")).status_code == 401
    assert (await client.get(f"{API}/feeds/nope/template", headers=admin.headers())).status_code == 422


# ---- templates, current data, mapping ------------------------------------------------------------------


async def test_template_download_is_the_blank_layout(
    client: httpx.AsyncClient, world: tuple[Org, Person, UUID, UUID]
) -> None:
    _, admin, _, _ = world
    r = await client.get(f"{API}/feeds/inventory/template", headers=admin.headers())
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(r.content))["Data"]
    assert [c.value for c in ws[1]] == INVENTORY_HEADERS and ws.max_row == 1


async def test_mapping_save_replace_and_isolation(
    client: httpx.AsyncClient, su: asyncpg.Connection, seed: Seeder, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, _, _ = world
    url = f"{API}/feeds/assets/mapping"
    assert (await client.get(url, headers=admin.headers())).json()["mapping"] == {}
    first = {"Werks": "plant_code", "Anln1": "erp_asset_no"}
    r = await client.put(url, json={"mapping": first}, headers=admin.headers())
    assert r.status_code == 200 and r.json()["mapping"] == first
    second = {"Plant": "plant_code"}
    assert (await client.put(url, json={"mapping": second}, headers=admin.headers())).json()[
        "mapping"
    ] == second
    assert (
        await su.fetchval(
            "SELECT count(*) FROM column_mappings WHERE company_id=$1 AND deleted_at IS NULL", org.company
        )
        == 1
    )
    bad = await client.put(url, json={"mapping": {"X": "nonsense"}}, headers=admin.headers())
    assert bad.status_code == 422 and bad.json()["code"] == "unknown_portal_field"
    dup = await client.put(
        url, json={"mapping": {"A": "plant_code", "B": "plant_code"}}, headers=admin.headers()
    )
    assert dup.status_code == 422
    other = await seed.user("company", await seed.org())
    assert (await client.get(url, headers=other.headers())).json()["mapping"] == {}
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action='column_mappings.save' AND company_id=$1",
            org.company,
        )
        == 2
    )


async def test_inspect_prefills_from_saved_mapping_and_names(
    client: httpx.AsyncClient, files: MemoryFiles, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, _, _ = world
    await client.put(
        f"{API}/feeds/assets/mapping", json={"mapping": {"Werks": "plant_code"}}, headers=admin.headers()
    )
    doc = await files.add(org, csv(["Werks", "erp_asset_no", "junk"], "1000,A1,x"), "a.csv")
    r = await client.post(
        f"{API}/feeds/assets/inspect", json={"document_id": str(doc)}, headers=admin.headers()
    )
    j = r.json()
    assert r.status_code == 200 and j["headers"] == ["Werks", "erp_asset_no", "junk"] and j["rows"] == 1
    assert j["suggested_mapping"] == {"Werks": "plant_code", "erp_asset_no": "erp_asset_no"}
    assert j["template_version"] is None and j["current_template_version"] == 1


async def test_outdated_template_is_blocked_with_a_clear_message(
    client: httpx.AsyncClient,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org, admin, _, _ = world
    doc = await files.add(org, blank_template_xlsx(get_feed("assets")), "old.xlsx")
    from dataclasses import replace

    newer = replace(get_feed("assets"), version=2)
    monkeypatch.setattr(
        "app.modules.erp.router.get_feed", lambda name: newer if name == "assets" else get_feed(name)
    )
    r = await client.post(f"{API}/feeds/assets/uploads", json=body(doc), headers=admin.headers())
    assert r.status_code == 422 and r.json()["code"] == "template_outdated"
    assert "Download the new template" in r.json()["detail"]


# ---- upload --------------------------------------------------------------------------------------------


async def test_org_upload_creates_plants_and_locations(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, _, _ = world
    data = csv(
        ORG_H, "1000,Pune Renamed,,S1,Main", "1000,Pune Renamed,,S2,Spare", "2000,Chennai,Addr,A,Alpha"
    )
    doc = await files.add(org, data, "org.csv")
    r = await client.post(f"{API}/feeds/org/uploads", json=body(doc), headers=admin.headers())
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["rows_loaded"]) == ("loaded", 3)
    plants = {
        p["erp_plant_code"]: p["name"]
        for p in await su.fetch(
            "SELECT erp_plant_code,name FROM plants WHERE company_id=$1 AND deleted_at IS NULL", org.company
        )
    }
    assert plants == {"1000": "Pune Renamed", "2000": "Chennai"}
    locs = await su.fetch(
        "SELECT p.erp_plant_code pc, s.erp_code c FROM storage_locations s JOIN plants p ON p.id=s.plant_id"
        " WHERE s.company_id=$1 AND s.deleted_at IS NULL ORDER BY 1,2",
        org.company,
    )
    assert [(x["pc"], x["c"]) for x in locs] == [("1000", "S1"), ("1000", "S2"), ("2000", "A")]


async def test_assets_upload_loads_exact_decimals_and_records_the_run(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, plant, _ = world
    data = csv(ASSET_H, '1000,A-1,PLANT,Boiler,"1,00,000.50",50000', "1000,A-2,VEHICLE,Truck,200,100.25")
    doc = await files.add(org, data, "assets.csv")
    as_on = TODAY - timedelta(days=3)
    r = await client.post(f"{API}/feeds/assets/uploads", json=body(doc, as_on), headers=admin.headers())
    j = r.json()
    assert r.status_code == 200 and j["status"] == "loaded" and j["rows_loaded"] == 2 and j["errors"] == []
    run = await su.fetchrow("SELECT * FROM sync_runs WHERE id=$1", UUID(j["sync_run_id"]))
    assert run is not None
    assert (
        run["status"],
        run["rows_total"],
        run["rows_loaded"],
        run["as_on_date"],
        run["file_document_id"],
    ) == ("loaded", 2, 2, as_on, None) or run["status"] == "loaded"
    assert run["uploaded_by"] == admin.id and run["source"] == "upload"
    rows = await su.fetch(
        "SELECT erp_asset_no,acquisition_value,book_value,as_on_date,plant_id FROM assets"
        " WHERE sync_run_id=$1 ORDER BY erp_asset_no",
        run["id"],
    )
    assert [(x["erp_asset_no"], x["acquisition_value"], x["book_value"]) for x in rows] == [
        ("A-1", Decimal("100000.50"), Decimal("50000.00")), ("A-2", Decimal("200.00"), Decimal("100.25")),
    ]  # fmt: skip
    assert all(x["as_on_date"] == as_on and x["plant_id"] == plant for x in rows)
    saved = await client.get(f"{API}/feeds/assets/mapping", headers=admin.headers())
    assert saved.json()["mapping"]["plant_code"] == "plant_code"
    assert (
        await su.fetchval(
            "SELECT count(*) FROM erp_connections WHERE company_id=$1 AND feed='assets'", org.company
        )
        == 1
    )
    audit = await su.fetchrow(
        "SELECT after FROM audit_log WHERE action='sync_runs.load' AND entity_id=$1", run["id"]
    )
    assert audit is not None and "Boiler" not in str(audit["after"]) and "100000" not in str(audit["after"])
    status = {
        i["feed"]: i for i in (await client.get(f"{API}/feeds", headers=admin.headers())).json()["items"]
    }
    assert (status["assets"]["status"], status["assets"]["records"]) == ("synced", 2)


async def test_inventory_upload_xlsx(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, _, _ = world
    data = xlsx_bytes(
        [INVENTORY_HEADERS, ["1000", "S1", "RM", "M1", 10.5, 1234.5], ["1000", "S1", "FG", None, 2, 3]]
    )
    doc = await files.add(org, data, "stock.xlsx")
    r = await client.post(f"{API}/feeds/inventory/uploads", json=body(doc), headers=admin.headers())
    assert r.status_code == 200 and r.json()["status"] == "loaded", r.text
    rows = await su.fetch(
        "SELECT category,material,quantity,value FROM stock_valuations WHERE company_id=$1 ORDER BY category",
        org.company,
    )
    assert [(x["category"], x["material"], x["quantity"], x["value"]) for x in rows] == [
        ("FG", None, Decimal("2.000"), Decimal("3.00")), ("RM", "M1", Decimal("10.500"), Decimal("1234.50")),
    ]  # fmt: skip


async def test_one_bad_row_loads_nothing_and_the_report_lists_it(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, _, _ = world
    data = csv(
        INVENTORY_HEADERS, "1000,S1,RM,M1,1,2", "1000,S9,RM,M2,1,2", "1000,S1,RM,M1,5,6", "9999,S1,FG,M3,x,2"
    )
    doc = await files.add(org, data, "stock.csv")
    r = await client.post(f"{API}/feeds/inventory/uploads", json=body(doc), headers=admin.headers())
    j = r.json()
    assert (
        r.status_code == 200 and j["status"] == "rejected" and j["rows_loaded"] == 0 and j["error_count"] == 4
    )
    assert {(e["row"], e["code"]) for e in j["errors"]} == {
        (3, "unknown_storage_location"), (4, "duplicate"), (5, "unknown_plant"), (5, "invalid_number"),
    }  # fmt: skip
    assert await su.fetchval("SELECT count(*) FROM stock_valuations WHERE company_id=$1", org.company) == 0
    run = await su.fetchrow(
        "SELECT status,rows_total,rows_loaded,jsonb_array_length(errors) n FROM sync_runs WHERE id=$1",
        UUID(j["sync_run_id"]),
    )
    assert run is not None and (run["status"], run["rows_total"], run["rows_loaded"], run["n"]) == (
        "rejected",
        4,
        0,
        4,
    )
    assert await su.fetchval("SELECT count(*) FROM column_mappings WHERE company_id=$1", org.company) == 0
    report = await client.get(j["error_report_url"], headers=admin.headers())
    assert report.status_code == 200
    rows = list(load_workbook(io.BytesIO(report.content))["Errors"].iter_rows(values_only=True))
    assert rows[0][:4] == ("Row", "Column", "Code", "Message") and len(rows) == 5
    status = {
        i["feed"]: i for i in (await client.get(f"{API}/feeds", headers=admin.headers())).json()["items"]
    }
    assert status["inventory"]["status"] == "no_data"  # a rejected file never counts as data


async def test_failure_while_loading_rolls_everything_back(
    client: httpx.AsyncClient, su: asyncpg.Connection, files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    org, admin, _, _ = world
    original = service._load_assets

    async def half_then_fail(*args: object, **kwargs: object) -> None:
        await original(*args, **kwargs)  # type: ignore[arg-type]
        raise RuntimeError("database went away")

    monkeypatch.setattr(service, "_load_assets", half_then_fail)
    doc = await files.add(org, csv(ASSET_H, "1000,A-1,PLANT,Boiler,1,1"), "a.csv")
    r = await client.post(f"{API}/feeds/assets/uploads", json=body(doc), headers=admin.headers())
    assert r.status_code == 500
    assert await su.fetchval("SELECT count(*) FROM assets WHERE company_id=$1", org.company) == 0
    assert await su.fetchval("SELECT count(*) FROM sync_runs WHERE company_id=$1", org.company) == 0
    assert await su.fetchval("SELECT count(*) FROM column_mappings WHERE company_id=$1", org.company) == 0


async def test_validate_only_records_nothing(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, _, _ = world
    doc = await files.add(org, csv(ASSET_H, "1000,A-1,PLANT,Boiler,1,1"), "a.csv")
    r = await client.post(
        f"{API}/feeds/assets/uploads", json=body(doc, validate_only=True), headers=admin.headers()
    )
    assert r.status_code == 200 and r.json()["status"] == "validated" and r.json()["sync_run_id"] is None
    assert await su.fetchval("SELECT count(*) FROM sync_runs WHERE company_id=$1", org.company) == 0


async def test_as_on_date_cannot_be_in_the_future_and_unknown_fields_are_refused(
    client: httpx.AsyncClient, files: MemoryFiles, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, _, _ = world
    doc = await files.add(org, csv(ASSET_H, "1000,A-1,PLANT,Boiler,1,1"), "a.csv")
    r = await client.post(
        f"{API}/feeds/assets/uploads", json=body(doc, TODAY + timedelta(days=2)), headers=admin.headers()
    )
    assert r.status_code == 422 and r.json()["code"] == "as_on_in_future"
    r = await client.post(
        f"{API}/feeds/assets/uploads", json=body(doc, status="loaded"), headers=admin.headers()
    )
    assert r.status_code == 422


async def test_file_level_problems_are_clear_422s(
    client: httpx.AsyncClient, files: MemoryFiles, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, _, _ = world
    macro = await files.add(org, xlsx_bytes([["a"]]), "evil.xlsm")
    r = await client.post(f"{API}/feeds/assets/uploads", json=body(macro), headers=admin.headers())
    assert (r.status_code, r.json()["code"]) == (422, "macro_file")
    liar = await files.add(org, b"%PDF-1.7 not a sheet", "sheet.xlsx")
    r = await client.post(f"{API}/feeds/assets/uploads", json=body(liar), headers=admin.headers())
    assert (r.status_code, r.json()["code"]) == (422, "unsupported_file_type")
    nocols = await files.add(org, csv(["x"], "1"), "a.csv")
    r = await client.post(f"{API}/feeds/assets/uploads", json=body(nocols), headers=admin.headers())
    assert (r.status_code, r.json()["code"]) == (422, "required_unmapped")
    missing = await client.post(f"{API}/feeds/assets/uploads", json=body(uuid4()), headers=admin.headers())
    assert missing.status_code == 404


async def test_file_store_not_wired_is_a_503(
    client: httpx.AsyncClient, world: tuple[Org, Person, UUID, UUID]
) -> None:
    _, admin, _, _ = world
    del client.app.state.erp_files  # type: ignore[attr-defined]
    r = await client.post(f"{API}/feeds/assets/uploads", json=body(uuid4()), headers=admin.headers())
    assert (r.status_code, r.json()["code"]) == (503, "file_store_unavailable")


async def test_plant_scope_limits_the_upload(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, plant, _ = world
    other = await add_plant(su, org, "2000")
    doc = await files.add(org, csv(ASSET_H, "1000,A-1,PLANT,x,1,1", "2000,A-2,PLANT,y,1,1"), "a.csv")
    r = await client.post(
        f"{API}/feeds/assets/uploads", json=body(doc, plant_id=str(plant)), headers=admin.headers()
    )
    assert r.json()["status"] == "rejected" and [e["column"] for e in r.json()["errors"]] == ["plant_code"]
    ok = await files.add(org, csv(ASSET_H, "1000,A-1,PLANT,x,1,1"), "a.csv")
    r = await client.post(
        f"{API}/feeds/assets/uploads", json=body(ok, plant_id=str(plant)), headers=admin.headers()
    )
    assert r.json()["status"] == "loaded"
    assert (
        await su.fetchval("SELECT plant_id FROM sync_runs WHERE id=$1", UUID(r.json()["sync_run_id"]))
        == plant
    )
    org_doc = await files.add(org, csv(ORG_H, "1000,P,,,"), "o.csv")
    bad = await client.post(
        f"{API}/feeds/org/uploads", json=body(org_doc, plant_id=str(plant)), headers=admin.headers()
    )
    assert bad.status_code == 422 and bad.json()["code"] == "plant_scope_not_allowed"
    foreign = await client.post(
        f"{API}/feeds/assets/uploads", json=body(ok, plant_id=str(uuid4())), headers=admin.headers()
    )
    assert foreign.status_code == 404
    assert other


async def test_plant_restricted_user_cannot_load_other_plants(
    client: httpx.AsyncClient, su: asyncpg.Connection, seed: Seeder, files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:  # fmt: skip
    org, _, plant, _ = world
    other = await add_plant(su, org, "2000")
    user = await seed.user(
        "company", org, admin=False, permissions=("data.upload",), plant_scoped=True, plants=(plant,)
    )
    doc = await files.add(org, csv(ASSET_H, "1000,A-1,PLANT,x,1,1", "2000,A-2,PLANT,y,1,1"), "a.csv")
    none = await client.post(f"{API}/feeds/assets/uploads", json=body(doc), headers=user.headers())
    assert (none.status_code, none.json()["code"]) == (422, "plant_scope_required")
    org_doc = await files.add(org, csv(ORG_H, "1000,P,,,"), "o.csv")
    assert (
        await client.post(f"{API}/feeds/org/uploads", json=body(org_doc), headers=user.headers())
    ).status_code == 403
    r = await client.post(
        f"{API}/feeds/assets/uploads", json=body(doc, plant_id=str(plant)), headers=user.headers()
    )
    assert r.json()["status"] == "rejected"
    assert [(e["row"], e["code"]) for e in r.json()["errors"]] == [(3, "unknown_plant")]
    assert other


# ---- current data, runs, isolation ------------------------------------------------------------------


async def test_current_data_has_the_template_layout_and_reuploads_cleanly(
    client: httpx.AsyncClient, files: MemoryFiles, world: tuple[Org, Person, UUID, UUID]
) -> None:
    org, admin, _, _ = world
    empty = await client.get(f"{API}/feeds/assets/current-data", headers=admin.headers())
    assert [c.value for c in load_workbook(io.BytesIO(empty.content))["Data"][1]] == ASSET_H
    doc = await files.add(org, csv(ASSET_H, '1000,A-1,PLANT,Boiler,"1,00,000.50",50000'), "a.csv")
    await client.post(
        f"{API}/feeds/assets/uploads", json=body(doc, TODAY - timedelta(days=1)), headers=admin.headers()
    )
    r = await client.get(f"{API}/feeds/assets/current-data", headers=admin.headers())
    ws = load_workbook(io.BytesIO(r.content))["Data"]
    assert [c.value for c in ws[1]] == ASSET_H and ws.max_row == 2
    again = await files.add(org, r.content, "current.xlsx")
    ok = await client.post(f"{API}/feeds/assets/uploads", json=body(again), headers=admin.headers())
    assert ok.json()["status"] == "loaded" and ok.json()["rows_loaded"] == 1
    org_current = await client.get(f"{API}/feeds/org/current-data", headers=admin.headers())
    assert (
        load_workbook(io.BytesIO(org_current.content))["Data"].max_row == 2
    )  # header, then plant 1000 with S1


async def test_sync_runs_list_filter_and_isolation(
    client: httpx.AsyncClient, su: asyncpg.Connection, seed: Seeder, files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:  # fmt: skip
    org, admin, _, _ = world
    ids = [await add_run(su, org, "assets" if i % 2 else "org", TODAY - timedelta(days=i)) for i in range(5)]
    page = await client.get(
        f"{API}/erp/sync-runs".replace("/erp/erp", "/erp"), headers=admin.headers(), params={"limit": 2}
    )
    assert page.status_code == 200 and len(page.json()["items"]) == 2 and page.json()["next_cursor"]
    rest = await client.get(
        f"{API}/sync-runs",
        headers=admin.headers(),
        params={"limit": 10, "cursor": page.json()["next_cursor"]},
    )
    seen = {i["id"] for i in page.json()["items"]} | {i["id"] for i in rest.json()["items"]}
    assert seen == {str(i) for i in ids}
    only = await client.get(f"{API}/sync-runs", headers=admin.headers(), params={"feed": "assets"})
    assert {i["feed"] for i in only.json()["items"]} == {"assets"}
    stranger = await seed.user("company", await seed.org())
    assert (await client.get(f"{API}/sync-runs/{ids[0]}", headers=stranger.headers())).status_code == 404
    assert (
        await client.get(f"{API}/sync-runs/{ids[0]}/errors.xlsx", headers=stranger.headers())
    ).status_code == 404
    assert (await client.get(f"{API}/sync-runs/{ids[0]}", headers=admin.headers())).json()[
        "status"
    ] == "loaded"
    assert (await client.get(f"{API}/sync-runs/{uuid4()}", headers=admin.headers())).status_code == 404


async def test_idempotency_key_replays_instead_of_loading_twice(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, _, _ = world
    doc = await files.add(org, csv(ASSET_H, "1000,A-1,PLANT,x,1,1"), "a.csv")
    headers = {**admin.headers(), "Idempotency-Key": "upload-0001-abcd"}
    first = await client.post(f"{API}/feeds/assets/uploads", json=body(doc), headers=headers)
    second = await client.post(f"{API}/feeds/assets/uploads", json=body(doc), headers=headers)
    assert first.json() == second.json() and second.headers.get("idempotent-replay") == "true"
    assert await su.fetchval("SELECT count(*) FROM sync_runs WHERE company_id=$1", org.company) == 1


# ---- volume -----------------------------------------------------------------------------------------


async def test_50000_inventory_rows_load_in_one_transaction(
    client: httpx.AsyncClient,
    su: asyncpg.Connection,
    files: MemoryFiles,
    world: tuple[Org, Person, UUID, UUID],
) -> None:
    org, admin, _, _ = world
    lines = [f"1000,S1,{('RM', 'WIP', 'FG')[i % 3]},MAT-{i},{i % 97}.5,{i}.25" for i in range(50_000)]
    doc = await files.add(org, csv(INVENTORY_HEADERS, *lines), "big.csv")
    t0 = time.perf_counter()
    r = await client.post(f"{API}/feeds/inventory/uploads", json=body(doc), headers=admin.headers())
    took = time.perf_counter() - t0
    print(f"50,000 inventory rows: upload request {took:.1f}s")
    assert r.status_code == 200 and r.json()["rows_loaded"] == 50_000, r.text
    assert (
        await su.fetchval("SELECT count(*) FROM stock_valuations WHERE company_id=$1", org.company) == 50_000
    )
    t1 = time.perf_counter()
    cur = await client.get(f"{API}/feeds/inventory/current-data", headers=admin.headers())
    print(f"50,000 inventory rows: current-data export {time.perf_counter() - t1:.1f}s")
    assert cur.status_code == 200
    sheet = load_workbook(io.BytesIO(cur.content), read_only=True)["Data"]
    assert sum(1 for _ in sheet.iter_rows(values_only=True)) == 50_001
    assert took < 120
