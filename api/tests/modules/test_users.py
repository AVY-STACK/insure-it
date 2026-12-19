"""AC-03-30..37, AC-05-01..10: people, roles, domains, consent on save."""

from uuid import uuid4

import asyncpg
import httpx
import pytest

from app.core.mail import RecordingMailSender
from tests.modules.conftest import CONSENT, Org, Person, Seeder


def new_user(email: str = "asha.verma@acme.example", **over: object) -> dict[str, object]:
    return {"name": "Asha Verma", "email": email, "phone": "+91 98765 43210", "consent": CONSENT, **over}


@pytest.fixture
async def world(seed: Seeder, notice: None) -> tuple[Org, Person, Person]:
    org = await seed.org()
    admin = await seed.user("company", org)
    await seed.user("company", org)  # a second admin
    reporter = await seed.user("company", org, admin=False, permissions=("policies.view",))
    return org, admin, reporter


async def test_create_user_stores_ciphertext_consent_and_sends_an_invite(
    client: httpx.AsyncClient,
    world: tuple[Org, Person, Person],
    su: asyncpg.Connection,
    mailer: RecordingMailSender,
) -> None:
    """AC-05-09, AC-03-33, A-11"""
    _org, admin, _ = world
    r = await client.post("/api/v1/users", json=new_user(), headers=admin.headers())
    assert r.status_code == 201, r.text
    u = r.json()
    assert u["email"] == "asha.verma@acme.example" and u["status"] == "invited" and u["is_admin"] is False
    row = await su.fetchrow(
        "SELECT name_enc, email_enc, phone_enc FROM users WHERE id=$1", __import__("uuid").UUID(u["id"])
    )
    assert row is not None and all(b"Asha" not in bytes(v) and b"acme" not in bytes(v) for v in row.values())
    consent = await su.fetchrow(
        "SELECT * FROM consent_records WHERE person_id=$1", __import__("uuid").UUID(u["id"])
    )
    assert consent is not None and (consent["purpose"], consent["notice_version"], consent["given_by"]) == (
        "run_insurance_claims", 1, admin.id,
    )  # fmt: skip
    msg = mailer.last("invite")
    assert msg.to == "asha.verma@acme.example" and "/accept-invite#t=" in msg.body
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE entity_id=$1 AND action='users.create'",
            __import__("uuid").UUID(u["id"]),
        )
        == 1
    )
    audit = await su.fetchval(
        "SELECT after::text FROM audit_log WHERE entity_id=$1 AND action='users.create'",
        __import__("uuid").UUID(u["id"]),
    )
    assert "asha" not in audit


async def test_consent_is_required_and_the_notice_must_be_published(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-05-08, AC-05-12, AC-05-13, C-01"""
    from tests.modules.conftest import set_notice

    org = await seed.org()
    admin = await seed.user("company", org)
    await set_notice(su, False)
    r = await client.post("/api/v1/users", json=new_user(), headers=admin.headers())
    assert r.status_code == 422 and r.json()["code"] == "notice_not_published"
    await set_notice(su, True)
    try:
        for body, code in (
            ({k: v for k, v in new_user().items() if k != "consent"}, "consent_required"),
            (new_user(consent={"notice_version": 7, "purpose": "run_insurance_claims"}), "notice_invalid"),
            (new_user(consent={"notice_version": 1, "purpose": "unknown_purpose"}), "notice_not_published"),
        ):
            r = await client.post("/api/v1/users", json=body, headers=admin.headers())
            assert (r.status_code, r.json()["code"]) == (422, code)
        r = await client.post(
            "/api/v1/users",
            json=new_user(consent={"purpose": "run_insurance_claims"}),
            headers=admin.headers(),
        )
        assert r.status_code == 422  # no version at all
        assert await su.fetchval("SELECT count(*) FROM users WHERE company_id=$1", org.company) == 1
    finally:
        await set_notice(su, False)


@pytest.mark.parametrize(
    ("email", "status", "code"),
    [
        ("a@other.example", 422, "domain_not_allowed"),
        ("a@mail.acme.example", 422, "domain_not_allowed"),
        ("a@gmail.com", 422, "generic_domain"),
        ("a@Yahoo.com", 422, "generic_domain"),
        ("not-an-email", 422, "validation_error"),
        ("a@ACME.example", 201, None),
    ],
)
async def test_allowed_email_domains(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person], email: str, status: int, code: str | None
) -> None:
    """AC-03-30, AC-03-32"""
    _, admin, _ = world
    r = await client.post("/api/v1/users", json=new_user(email), headers=admin.headers())
    assert r.status_code == status
    if code:
        assert r.json()["code"] == code


async def test_company_without_a_domain_cannot_add_users(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, notice: None
) -> None:
    """AC-03-31, C-08"""
    org = await seed.org()
    admin = await seed.user("company", org)
    await su.execute("DELETE FROM allowed_email_domains WHERE company_id=$1", org.company)
    r = await client.post("/api/v1/users", json=new_user(), headers=admin.headers())
    assert r.status_code == 422 and r.json()["code"] == "no_allowed_domains"


async def test_same_email_twice_is_409_but_another_company_is_separate(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person], seed: Seeder
) -> None:
    """AC-03-33"""
    _, admin, _ = world
    assert (await client.post("/api/v1/users", json=new_user(), headers=admin.headers())).status_code == 201
    dup = await client.post(
        "/api/v1/users", json=new_user("ASHA.verma@acme.example"), headers=admin.headers()
    )
    assert dup.status_code == 409 and dup.json()["code"] == "email_taken"
    other = await seed.org()
    other_admin = await seed.user("company", other)
    assert (
        await client.post("/api/v1/users", json=new_user(), headers=other_admin.headers())
    ).status_code == 201


async def test_a_body_cannot_name_another_company_or_set_workflow_fields(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person], seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-39, I-6"""
    _, admin, _ = world
    other = await seed.org()
    for extra in (
        {"company_id": str(other.company)},
        {"group_id": str(other.group)},
        {"status": "active"},
        {"created_by": str(uuid4())},
    ):
        r = await client.post("/api/v1/users", json=new_user(**extra), headers=admin.headers())
        assert r.status_code == 422
    assert await su.fetchval("SELECT count(*) FROM users WHERE company_id=$1", other.company) == 0


async def test_only_admins_manage_people_and_other_companies_are_invisible(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person], seed: Seeder
) -> None:
    """AC-05-06, AC-03-44"""
    _org, admin, reporter = world
    made = (await client.post("/api/v1/users", json=new_user(), headers=admin.headers())).json()
    assert (await client.get("/api/v1/users", headers=reporter.headers())).status_code == 403
    assert (
        await client.post("/api/v1/users", json=new_user("b@acme.example"), headers=reporter.headers())
    ).status_code == 403
    other_admin = await seed.user("company", await seed.org())
    assert (await client.get(f"/api/v1/users/{made['id']}", headers=other_admin.headers())).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/users/{made['id']}", json={"is_admin": True}, headers=other_admin.headers()
        )
    ).status_code == 404
    assert (await client.get(f"/api/v1/users/{uuid4()}", headers=admin.headers())).status_code == 404


async def test_list_is_paginated_and_filters(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person]
) -> None:
    """AC-04-19"""
    _, admin, _ = world
    for i in range(5):
        r = await client.post("/api/v1/users", json=new_user(f"p{i}@acme.example"), headers=admin.headers())
        assert r.status_code == 201
    seen: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": 3, **({"cursor": cursor} if cursor else {})}
        page = (await client.get("/api/v1/users", params=params, headers=admin.headers())).json()
        seen += [u["id"] for u in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 8  # 3 seeded + 5 created
    assert (
        await client.get("/api/v1/users", params={"limit": 101}, headers=admin.headers())
    ).status_code == 422
    assert (
        await client.get("/api/v1/users", params={"cursor": "junk"}, headers=admin.headers())
    ).status_code == 400
    by_mail = await client.get("/api/v1/users", params={"email": "p3@acme.example"}, headers=admin.headers())
    assert [u["email"] for u in by_mail.json()["items"]] == ["p3@acme.example"]
    invited = await client.get("/api/v1/users", params={"status": "invited"}, headers=admin.headers())
    assert len(invited.json()["items"]) == 5


async def test_editing_before_and_after_first_sign_in(
    client: httpx.AsyncClient,
    world: tuple[Org, Person, Person],
    su: asyncpg.Connection,
    mailer: RecordingMailSender,
) -> None:
    """AC-03-34, AC-05-10, A-10"""
    _org, admin, _ = world
    u = (await client.post("/api/v1/users", json=new_user(), headers=admin.headers())).json()
    path = f"/api/v1/users/{u['id']}"
    ok = await client.patch(
        path, json={"phone": "+91 99999 11111", "consent": CONSENT}, headers=admin.headers()
    )
    assert ok.status_code == 200 and ok.json()["phone"] == "+91 99999 11111"
    no_consent = await client.patch(path, json={"phone": "+91 99999 22222"}, headers=admin.headers())
    assert no_consent.status_code == 422 and no_consent.json()["code"] == "consent_required"
    only_admin_flag = await client.patch(
        path, json={"is_admin": True}, headers=admin.headers()
    )  # no personal data: no consent
    assert only_admin_flag.status_code == 200
    await su.execute("UPDATE users SET first_signin_at = now() WHERE id=$1", __import__("uuid").UUID(u["id"]))
    # an admin's correction of name or phone is allowed and audited
    fixed = await client.patch(path, json={"name": "Asha V", "consent": CONSENT}, headers=admin.headers())
    assert fixed.status_code == 200 and fixed.json()["name"] == "Asha V"
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE entity_id=$1 AND action='users.update'",
            __import__("uuid").UUID(u["id"]),
        )
        >= 3
    )
    # a person cannot edit their own locked details
    mine = await client.patch(
        f"/api/v1/users/{admin.id}", json={"name": "Me", "consent": CONSENT}, headers=admin.headers()
    )
    assert mine.status_code == 403 and mine.json()["code"] == "locked_after_signin"
    # an e-mail change after first sign-in needs the admin's fresh authenticator code
    change = {"email": "asha.new@acme.example", "consent": CONSENT}
    assert (await client.patch(path, json=change, headers=admin.headers())).json()[
        "code"
    ] == "fresh_totp_required"
    assert (
        await client.patch(path, json={**change, "totp_code": "000000"}, headers=admin.headers())
    ).status_code == 403
    done = await client.patch(path, json={**change, "totp_code": admin.code()}, headers=admin.headers())
    assert (
        done.status_code == 200
        and done.json()["email"] == "asha.new@acme.example"
        and done.json()["status"] == "invited"
    )
    assert mailer.last("kind_email_changed").to == "asha.verma@acme.example"
    assert mailer.last("invite").to == "asha.new@acme.example"
    again = await client.patch(
        path, json={**change, "email": "x@acme.example", "totp_code": admin.code()}, headers=admin.headers()
    )
    assert again.status_code == 403  # the same authenticator step is not accepted twice


async def test_last_admin_cannot_be_deactivated_or_deleted(
    client: httpx.AsyncClient, seed: Seeder, notice: None
) -> None:
    """AC-03-35"""
    org = await seed.org()
    solo = await seed.user("company", org)
    for call in (
        client.post(f"/api/v1/users/{solo.id}/deactivate", headers=solo.headers()),
        client.request("DELETE", f"/api/v1/users/{solo.id}", headers=solo.headers()),
    ):
        r = await call
        assert r.status_code == 409 and r.json()["code"] == "last_admin"
    second = await seed.user("company", org)
    ok = await client.post(f"/api/v1/users/{second.id}/deactivate", headers=solo.headers())
    assert ok.status_code == 200 and ok.json()["status"] == "inactive"
    assert (await client.post(f"/api/v1/users/{second.id}/reactivate", headers=solo.headers())).json()[
        "status"
    ] == "active"
    assert (
        await client.post(f"/api/v1/users/{second.id}/reactivate", headers=solo.headers())
    ).status_code == 409


async def test_soft_delete_hides_and_the_tier_above_restores(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person], seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-37"""
    org, admin, _reporter = world
    u = (await client.post("/api/v1/users", json=new_user(), headers=admin.headers())).json()
    assert (
        await client.request("DELETE", f"/api/v1/users/{u['id']}", headers=admin.headers())
    ).status_code == 204
    row = await su.fetchrow(
        "SELECT deleted_at, deleted_by FROM users WHERE id=$1", __import__("uuid").UUID(u["id"])
    )
    assert row is not None and row["deleted_at"] and row["deleted_by"] == admin.id
    assert (await client.get(f"/api/v1/users/{u['id']}", headers=admin.headers())).status_code == 404
    listing = await client.get("/api/v1/users", headers=admin.headers())
    assert u["id"] not in [x["id"] for x in listing.json()["items"]]
    deleted = await client.get("/api/v1/users", params={"deleted": True}, headers=admin.headers())
    assert [x["id"] for x in deleted.json()["items"]] == [u["id"]]
    # a company admin deleted it, so only the group admin can restore
    assert (await client.post(f"/api/v1/users/{u['id']}/restore", headers=admin.headers())).status_code == 403
    group_admin = await seed.user("group", org)
    back = await client.post(f"/api/v1/users/{u['id']}/restore", headers=group_admin.headers(org.company))
    assert back.status_code == 200 and back.json()["deleted_at"] is None


async def test_roles_and_the_starting_grid(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person]
) -> None:
    """AC-05-04, AC-05-06"""
    _, admin, reporter = world
    made = await client.post(
        "/api/v1/roles",
        json={"name": "Viewer", "permissions": ["policies.view", "reports.view"]},
        headers=admin.headers(),
    )
    assert made.status_code == 201 and made.json()["permissions"] == ["policies.view", "reports.view"]
    bad = await client.post(
        "/api/v1/roles", json={"name": "Odd", "permissions": ["claims.delete_all"]}, headers=admin.headers()
    )
    assert bad.status_code == 422
    dup = await client.post(
        "/api/v1/roles", json={"name": "viewer", "permissions": []}, headers=admin.headers()
    )
    assert dup.status_code == 409
    rid = made.json()["id"]
    edit = await client.patch(
        f"/api/v1/roles/{rid}",
        json={"permissions": ["policies.view"], "plant_scoped": True},
        headers=admin.headers(),
    )
    assert edit.json()["permissions"] == ["policies.view"] and edit.json()["plant_scoped"] is True
    assert (
        await client.patch(f"/api/v1/roles/{rid}", json={"name": "x"}, headers=reporter.headers())
    ).status_code == 403
    assert (await client.get("/api/v1/roles", headers=reporter.headers())).status_code == 403
    assert (await client.get(f"/api/v1/roles/{uuid4()}", headers=admin.headers())).status_code == 404
    assert (
        await client.request("DELETE", f"/api/v1/roles/{rid}", headers=admin.headers())
    ).status_code == 204
    assert (await client.get(f"/api/v1/roles/{rid}", headers=admin.headers())).status_code == 404
    perms = await client.get("/api/v1/permissions", headers=reporter.headers())
    assert perms.status_code == 200 and len(perms.json()["items"]) == 12


async def test_role_in_use_cannot_be_deleted_and_roles_drive_permissions(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person]
) -> None:
    """AC-05-03, AC-05-05"""
    _, admin, reporter = world
    role = (
        await client.post(
            "/api/v1/roles", json={"name": "Desk", "permissions": ["policies.view"]}, headers=admin.headers()
        )
    ).json()
    done = await client.put(
        f"/api/v1/users/{reporter.id}/roles", json={"ids": [role["id"]]}, headers=admin.headers()
    )
    assert done.status_code == 200 and [r["name"] for r in done.json()["roles"]] == ["Desk"]
    assert (
        await client.request("DELETE", f"/api/v1/roles/{role['id']}", headers=admin.headers())
    ).status_code == 409
    me = await client.get("/api/v1/me", headers=reporter.headers())
    assert "policies.view" in me.json()["permissions"]
    await client.patch(
        f"/api/v1/roles/{role['id']}", json={"permissions": ["reports.view"]}, headers=admin.headers()
    )
    me = await client.get("/api/v1/me", headers=reporter.headers())
    assert me.json()["permissions"] == ["reports.view"]  # at once, not at the next refresh
    bad = await client.put(
        f"/api/v1/users/{reporter.id}/roles", json={"ids": [str(uuid4())]}, headers=admin.headers()
    )
    assert bad.status_code == 422
    assert (
        await client.put(f"/api/v1/users/{reporter.id}/roles", json={"ids": []}, headers=admin.headers())
    ).json()["roles"] == []


async def test_group_and_platform_users(client: httpx.AsyncClient, seed: Seeder, notice: None) -> None:
    """AC-06-19"""
    org = await seed.org()
    ga = await seed.user("group", org)
    await seed.user("group", org)
    pa = await seed.user("platform")
    body = new_user("second.admin@avy.example")
    assert (await client.post("/api/v1/group/users", json=body, headers=ga.headers())).status_code == 201
    assert (await client.post("/api/v1/group/users", json=body, headers=pa.headers())).status_code == 403
    made = await client.post("/api/v1/platform/users", json=body, headers=pa.headers())
    assert made.status_code == 201 and made.json()["is_admin"] is True and made.json()["tier"] == "platform"
    assert (
        await client.post("/api/v1/platform/users", json=new_user("x@avy.example"), headers=ga.headers())
    ).status_code == 403
    page = await client.get("/api/v1/group/users", headers=ga.headers())
    assert all(u["tier"] == "group" for u in page.json()["items"])
    assert (await client.get("/api/v1/users", headers=pa.headers())).status_code == 400  # no company chosen
    assert (await client.get("/api/v1/users", headers=ga.headers(uuid4()))).status_code == 404


async def test_group_admin_acts_on_a_chosen_company_only_inside_its_group(
    client: httpx.AsyncClient, seed: Seeder, notice: None
) -> None:
    """A-6 test_company_header_outside_group_rejected"""
    mine, theirs = await seed.org(), await seed.org()
    ga = await seed.user("group", mine)
    await seed.user("company", mine)
    ok = await client.get("/api/v1/users", headers=ga.headers(mine.company))
    assert ok.status_code == 200 and len(ok.json()["items"]) == 1
    assert (await client.get("/api/v1/users", headers=ga.headers(theirs.company))).status_code == 404
    assert (
        await client.get("/api/v1/users", headers={**ga.headers(), "X-Company-Id": "not-a-uuid"})
    ).status_code == 400
    # a company user's header is ignored: they only ever work on their own company
    cu = await seed.user("company", theirs)
    r = await client.get("/api/v1/users", headers=cu.headers(mine.company))
    assert (
        r.status_code == 200
        and all(u["id"] != str(ga.id) for u in r.json()["items"])
        and len(r.json()["items"]) == 1
    )


async def test_platform_needs_a_read_write_grant_to_create_a_company_admin(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, notice: None
) -> None:
    """D-008, AC-06-05..07"""
    org = await seed.org()
    pa = await seed.user("platform")
    assert (await client.get("/api/v1/users", headers=pa.headers(org.company))).status_code == 404  # no grant
    gid = await su.fetchval(
        "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,granted_by)"
        " VALUES('company',$1,$2,'read_only',now()+interval '1 day','help',$3) RETURNING id",
        org.group, org.company, uuid4(),
    )  # fmt: skip
    assert (await client.get("/api/v1/users", headers=pa.headers(org.company))).status_code == 200
    denied = await client.post("/api/v1/users", json=new_user(is_admin=True), headers=pa.headers(org.company))
    assert denied.status_code == 403
    rw = await su.fetchval(
        "INSERT INTO support_grants(scope,group_id,company_id,mode,ends_at,reason,granted_by)"
        " VALUES('company',$1,$2,'read_write',now()+interval '1 day','help',$3) RETURNING id",
        org.group, org.company, uuid4(),
    )  # fmt: skip
    ok = await client.post("/api/v1/users", json=new_user(is_admin=True), headers=pa.headers(org.company))
    assert ok.status_code == 201
    audit = await su.fetchrow(
        "SELECT support_session, actor_tier FROM audit_log WHERE entity_id=$1 AND action='users.create'",
        __import__("uuid").UUID(ok.json()["id"]),
    )
    assert audit is not None and audit["support_session"] is True and audit["actor_tier"] == "platform"
    await su.execute("UPDATE support_grants SET revoked_at=now() WHERE id = ANY($1)", [gid, rw])
    assert (await client.get("/api/v1/users", headers=pa.headers(org.company))).status_code == 404
