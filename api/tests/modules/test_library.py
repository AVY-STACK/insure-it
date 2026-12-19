"""STAGE-9 platform library: all signed-in people read, only the platform tier writes, writes are audited."""

import json
from typing import Any
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from tests.modules.conftest import Org, Person, Seeder

API = "/api/v1"


@pytest.fixture
async def people(seed: Seeder) -> tuple[Org, Person, Person, Person]:
    org = await seed.org()
    return org, await seed.user("platform"), await seed.user("group", org), await seed.user("company", org)


async def audit_count(su: asyncpg.Connection, entity: str, action: str) -> int:
    return int(
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE entity_id=$1 AND action=$2", UUID(entity), action
        )
    )


async def test_policy_types_show_their_feeds_and_register_only_flag(
    client: httpx.AsyncClient, people: tuple[Org, Person, Person, Person]
) -> None:
    """AC-09-33."""
    _, _, group, company = people
    for who in (group, company):
        r = await client.get(f"{API}/policy-types", params={"limit": 100}, headers=who.headers())
        assert r.status_code == 200
        by = {t["code"]: t for t in r.json()["items"]}
        assert by["FIRE"]["erp_feeds"] == ["org", "assets", "inventory"] and not by["FIRE"]["register_only"]
        assert by["STOCK"]["erp_feeds"] == ["org", "inventory"]
        assert by["WC"]["erp_feeds"] == [] and by["WC"]["register_only"]
    assert (await client.get(f"{API}/policy-types")).status_code == 401


async def test_only_platform_writes_policy_types_and_the_write_is_audited(
    client: httpx.AsyncClient, su: asyncpg.Connection, people: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, group, company = people
    code = f"T{uuid4().hex[:8].upper()}"
    body = {"code": code, "name": f"Type {code}", "erp_feeds": ["org", "assets"]}
    for who in (group, company):
        assert (await client.post(f"{API}/policy-types", json=body, headers=who.headers())).status_code == 403
    r = await client.post(f"{API}/policy-types", json=body, headers=platform.headers())
    assert r.status_code == 201 and r.json()["register_only"] is False
    tid = r.json()["id"]
    assert await audit_count(su, tid, "library.policy_type_create") == 1
    assert (
        await client.post(f"{API}/policy-types", json=body, headers=platform.headers())
    ).status_code == 409
    assert (
        await client.post(
            f"{API}/policy-types", json={**body, "code": "bad code"}, headers=platform.headers()
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{API}/policy-types", json={**body, "erp_feeds": ["x"]}, headers=platform.headers()
        )
    ).status_code == 422
    up = await client.patch(f"{API}/policy-types/{tid}", json={"erp_feeds": []}, headers=platform.headers())
    assert up.status_code == 200 and up.json()["register_only"] is True and up.json()["erp_feeds"] == []
    assert await audit_count(su, tid, "library.policy_type_update") == 1
    assert (
        await client.patch(f"{API}/policy-types/{tid}", json={"name": None}, headers=platform.headers())
    ).status_code == 422
    assert (
        await client.patch(f"{API}/policy-types/{uuid4()}", json={"name": "x"}, headers=platform.headers())
    ).status_code == 404
    assert (
        await client.patch(f"{API}/policy-types/{tid}", json={"name": "x"}, headers=company.headers())
    ).status_code == 403


async def test_insurers_crud_with_unique_names_and_soft_delete(
    client: httpx.AsyncClient, su: asyncpg.Connection, people: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, _, company = people
    name = f"Insurer {uuid4().hex}"
    h = platform.headers()
    assert (
        await client.post(f"{API}/insurers", json={"name": name}, headers=company.headers())
    ).status_code == 403
    r = await client.post(
        f"{API}/insurers", json={"name": name, "default_claims_email": "claims@ins.example"}, headers=h
    )
    assert r.status_code == 201
    iid = r.json()["id"]
    assert (await client.post(f"{API}/insurers", json={"name": name.upper()}, headers=h)).status_code == 409
    assert (
        await client.post(f"{API}/insurers", json={"name": "x", "default_claims_email": "nope"}, headers=h)
    ).status_code == 422
    up = await client.patch(f"{API}/insurers/{iid}", json={"irdai_reg_no": "IRDAI-1"}, headers=h)
    assert up.status_code == 200 and up.json()["irdai_reg_no"] == "IRDAI-1"
    row = await su.fetchrow(
        "SELECT before::text b, after::text a FROM audit_log"
        " WHERE entity_id=$1 AND action='library.insurer_update'",
        UUID(iid),
    )
    assert (
        row is not None
        and json.loads(row["b"]) == {"irdai_reg_no": None}
        and json.loads(row["a"]) == {"irdai_reg_no": "IRDAI-1"}
    )
    found = await client.get(f"{API}/insurers", params={"q": name[:12].lower()}, headers=company.headers())
    assert iid in [i["id"] for i in found.json()["items"]]
    assert (await client.delete(f"{API}/insurers/{iid}", headers=company.headers())).status_code == 403
    assert (await client.delete(f"{API}/insurers/{iid}", headers=h)).status_code == 204
    assert (await client.delete(f"{API}/insurers/{iid}", headers=h)).status_code == 404
    assert iid not in [
        i["id"]
        for i in (await client.get(f"{API}/insurers", params={"q": name[:12]}, headers=h)).json()["items"]
    ]
    assert (
        await client.post(f"{API}/insurers", json={"name": name}, headers=h)
    ).status_code == 201  # name is free again
    assert await audit_count(su, iid, "library.insurer_delete") == 1


async def test_timeline_defaults_are_upserted_filtered_and_deleted(
    client: httpx.AsyncClient, su: asyncpg.Connection, people: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, _, company = people
    h = platform.headers()
    ins = (await client.post(f"{API}/insurers", json={"name": f"I {uuid4().hex}"}, headers=h)).json()["id"]
    t = await su.fetchval("SELECT id FROM policy_types WHERE code='FIRE'")
    url = f"{API}/timeline-defaults/{t}/{ins}"
    days: dict[str, Any] = {"intimation_days": 7, "document_days": 30, "survey_days": 15}
    assert (await client.put(url, json=days, headers=company.headers())).status_code == 403
    first = await client.put(url, json=days, headers=h)
    again = await client.put(url, json={**days, "intimation_days": 10}, headers=h)
    assert first.status_code == again.status_code == 200 and first.json()["id"] == again.json()["id"]
    assert again.json()["intimation_days"] == 10
    listed = await client.get(
        f"{API}/timeline-defaults",
        params={"policy_type_id": str(t), "insurer_id": ins},
        headers=company.headers(),
    )
    assert [i["intimation_days"] for i in listed.json()["items"]] == [10]
    row = await su.fetchrow(
        "SELECT before::text b FROM audit_log WHERE entity_id=$1"
        " AND action='library.timeline_put' ORDER BY at DESC",
        UUID(first.json()["id"]),
    )
    assert row is not None and json.loads(row["b"])["intimation_days"] == 7
    assert (await client.put(url, json={**days, "survey_days": 0}, headers=h)).status_code == 422
    assert (
        await client.put(f"{API}/timeline-defaults/{uuid4()}/{ins}", json=days, headers=h)
    ).status_code == 404
    assert (
        await client.delete(f"{API}/timeline-defaults/{first.json()['id']}", headers=h)
    ).status_code == 204
    gone = await client.get(f"{API}/timeline-defaults", params={"insurer_id": ins}, headers=h)
    assert gone.json()["items"] == []


async def test_document_categories_are_added_and_changed_by_platform_only(
    client: httpx.AsyncClient, su: asyncpg.Connection, people: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, _, company = people
    name = f"Cat {uuid4().hex[:8]}"
    body = {"attached_to": "policy", "name": name, "tracks_expiry": True}
    assert (
        await client.post(f"{API}/document-categories", json=body, headers=company.headers())
    ).status_code == 403
    r = await client.post(f"{API}/document-categories", json=body, headers=platform.headers())
    assert r.status_code == 201 and r.json()["tracks_expiry"] is True
    assert (
        await client.post(f"{API}/document-categories", json=body, headers=platform.headers())
    ).status_code == 409
    assert (
        await client.post(
            f"{API}/document-categories", json={**body, "attached_to": "plant"}, headers=platform.headers()
        )
    ).status_code == 422
    up = await client.patch(
        f"{API}/document-categories/{r.json()['id']}",
        json={"tracks_expiry": False},
        headers=platform.headers(),
    )
    assert up.status_code == 200 and up.json()["tracks_expiry"] is False
    listed = await client.get(
        f"{API}/document-categories", params={"attached_to": "policy"}, headers=company.headers()
    )
    assert name in [c["name"] for c in listed.json()["items"]]
    assert await audit_count(su, r.json()["id"], "library.category_update") == 1


async def test_checklist_items_are_filtered_by_type_insurer_and_stage(
    client: httpx.AsyncClient, su: asyncpg.Connection, people: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, _, company = people
    h = platform.headers()
    ins = (await client.post(f"{API}/insurers", json={"name": f"I {uuid4().hex}"}, headers=h)).json()["id"]
    other = (await client.post(f"{API}/insurers", json={"name": f"I {uuid4().hex}"}, headers=h)).json()["id"]
    t = str(await su.fetchval("SELECT id FROM policy_types WHERE code='FIRE'"))
    base = {"policy_type_id": t, "claim_stage": "documents"}
    assert (
        await client.post(
            f"{API}/checklist-items", json={**base, "document_name": "FIR"}, headers=company.headers()
        )
    ).status_code == 403
    general = (
        await client.post(
            f"{API}/checklist-items", json={**base, "document_name": f"General {uuid4().hex[:6]}"}, headers=h
        )
    ).json()
    mine = (
        await client.post(
            f"{API}/checklist-items",
            json={**base, "insurer_id": ins, "document_name": "Mine", "mandatory": False},
            headers=h,
        )
    ).json()
    theirs = (
        await client.post(
            f"{API}/checklist-items", json={**base, "insurer_id": other, "document_name": "Theirs"}, headers=h
        )
    ).json()
    dup = await client.post(
        f"{API}/checklist-items", json={**base, "insurer_id": ins, "document_name": "Mine"}, headers=h
    )
    assert dup.status_code == 409
    assert (
        await client.post(
            f"{API}/checklist-items", json={**base, "document_name": "x", "claim_stage": "nope"}, headers=h
        )
    ).status_code == 422
    r = await client.get(
        f"{API}/checklist-items",
        params={"policy_type_id": t, "insurer_id": ins, "limit": 100},
        headers=company.headers(),
    )
    ids = {i["id"] for i in r.json()["items"]}
    assert mine["id"] in ids and general["id"] in ids and theirs["id"] not in ids
    staged = await client.get(
        f"{API}/checklist-items", params={"insurer_id": ins, "claim_stage": "survey"}, headers=h
    )
    assert staged.json()["items"] == []
    up = await client.patch(
        f"{API}/checklist-items/{mine['id']}", json={"mandatory": True, "claim_stage": "survey"}, headers=h
    )
    assert up.status_code == 200 and up.json()["mandatory"] is True and up.json()["claim_stage"] == "survey"
    assert (
        await client.patch(f"{API}/checklist-items/{mine['id']}", json={"mandatory": None}, headers=h)
    ).status_code == 422
    assert (
        await client.delete(f"{API}/checklist-items/{mine['id']}", headers=company.headers())
    ).status_code == 403
    assert (await client.delete(f"{API}/checklist-items/{mine['id']}", headers=h)).status_code == 204
    assert (
        await client.patch(f"{API}/checklist-items/{mine['id']}", json={"mandatory": True}, headers=h)
    ).status_code == 404
    assert await audit_count(su, mine["id"], "library.checklist_delete") == 1


async def test_letter_templates_are_listed_for_everyone_and_not_writable(
    client: httpx.AsyncClient, people: tuple[Org, Person, Person, Person]
) -> None:
    _, platform, _, company = people
    r = await client.get(f"{API}/letter-templates", headers=company.headers())
    assert r.status_code == 200
    assert {i["type"] for i in r.json()["items"]} >= {
        "intimation_of_loss",
        "claim_cover_letter",
        "stock_declaration",
    }
    assert (
        await client.post(f"{API}/letter-templates", json={}, headers=platform.headers())
    ).status_code == 405
    assert (await client.get(f"{API}/letter-templates")).status_code == 401
