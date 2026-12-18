"""AC-05-14..21, AC-05-24, AC-05-29, /me, notifications, notices, withdrawal, DPDP checks."""

from collections.abc import AsyncIterator
from uuid import uuid4

import asyncpg
import httpx
import pytest

from app.core.crypto import FieldCipher, email_hmac
from app.core.keys import PLATFORM_SCOPE_ID
from tests.modules.conftest import CONSENT, Org, Person, Seeder, set_notice

API = "/api/v1"
PURPOSE = "run_insurance_claims"


@pytest.fixture
async def world(seed: Seeder, notice: None) -> tuple[Org, Person, Person, Person, Person]:
    org = await seed.org()
    platform = await seed.user("platform")
    await seed.user("platform")
    group = await seed.user("group", org)
    admin = await seed.user("company", org)
    await seed.user("company", org)
    return (
        org,
        platform,
        group,
        admin,
        await seed.user("company", org, admin=False, permissions=("policies.view",)),
    )


@pytest.fixture
async def clean_rules(su: asyncpg.Connection) -> AsyncIterator[None]:
    yield
    await su.execute("UPDATE retention_rules SET years = NULL, end_action = NULL")


async def give_consent(client: httpx.AsyncClient, who: Person) -> None:
    r = await client.post(
        f"{API}/me/privacy/consent", json={"purpose": PURPOSE, "notice_version": 1}, headers=who.headers()
    )
    assert r.status_code == 204, r.text


# ---- /me, preferences, notifications ------------------------------------------------------------------


async def test_me_returns_the_person_scope_and_permissions(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    org, platform, _group, admin, reporter = world
    me = (await client.get(f"{API}/me", headers=admin.headers())).json()
    assert me["tier"] == "company" and me["is_admin"] is True and me["name"] == "Test Person"
    assert me["company"]["id"] == str(org.company) and me["group"]["id"] == str(org.group)
    assert len(me["permissions"]) == 12 and me["support_session"] is None
    assert (await client.get(f"{API}/me", headers=reporter.headers())).json()["permissions"] == [
        "policies.view"
    ]
    assert (await client.get(f"{API}/me", headers=platform.headers())).json()["permissions"] == []
    assert (await client.get(f"{API}/me")).status_code == 401
    assert (await client.get(f"{API}/me", headers={"Authorization": "Bearer junk"})).status_code == 401


async def test_preferences_persist_and_reject_unknown_values(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    """AC-05-29"""
    _, _, _, admin, _ = world
    h = admin.headers()
    assert (
        await client.patch(f"{API}/me/preferences", json={"theme": "purple"}, headers=h)
    ).status_code == 422
    assert (await client.patch(f"{API}/me/preferences", json={"role": "x"}, headers=h)).status_code == 422
    r = await client.patch(
        f"{API}/me/preferences", json={"theme": "dark", "email_notifications": False}, headers=h
    )
    assert r.status_code == 200 and r.json() == {"theme_preference": "dark", "email_notifications": False}
    again = (await client.get(f"{API}/me", headers=h)).json()
    assert (again["theme_preference"], again["email_notifications"]) == ("dark", False)
    r = await client.patch(f"{API}/me/preferences", json={"theme": "light"}, headers=h)
    assert r.json()["email_notifications"] is False


async def test_notifications_are_own_paged_and_can_be_read(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], su: asyncpg.Connection
) -> None:
    _, _, _, admin, reporter = world
    for i in range(3):
        await su.execute(
            "INSERT INTO notifications(user_id,type,title) VALUES($1,'t',$2)", admin.id, f"N{i}",
        )  # fmt: skip
    await su.execute(
        "INSERT INTO notifications(user_id,type,title) VALUES($1,'t','private')", reporter.id,
    )  # fmt: skip
    h = admin.headers()
    page = (await client.get(f"{API}/notifications?limit=2", headers=h)).json()
    assert len(page["items"]) == 2 and page["unread_count"] == 3 and page["next_cursor"]
    rest = (await client.get(f"{API}/notifications?limit=2&cursor={page['next_cursor']}", headers=h)).json()
    assert len(rest["items"]) == 1
    assert all(n["title"] != "private" for n in page["items"] + rest["items"])
    nid = page["items"][0]["id"]
    assert (await client.post(f"{API}/notifications/{nid}/read", json={}, headers=h)).status_code == 204
    assert (await client.get(f"{API}/notifications", headers=h)).json()["unread_count"] == 2
    assert (
        await client.post(f"{API}/notifications/{nid}/read", json={}, headers=reporter.headers())
    ).status_code == 404
    assert (await client.post(f"{API}/notifications/{uuid4()}/read", json={}, headers=h)).status_code == 404
    assert (await client.post(f"{API}/notifications/read-all", json={}, headers=h)).status_code == 204
    assert (await client.get(f"{API}/notifications", headers=h)).json()["unread_count"] == 0
    assert (await client.get(f"{API}/notifications?limit=500", headers=h)).status_code == 422


async def test_leave_support_session_is_for_platform_only(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person]
) -> None:
    _, platform, _, admin, _ = world
    assert (
        await client.post(f"{API}/support-sessions/current/leave", json={}, headers=platform.headers())
    ).status_code == 204
    assert (
        await client.post(f"{API}/support-sessions/current/leave", json={}, headers=admin.headers())
    ).status_code == 403


# ---- notices ------------------------------------------------------------------------------------------


async def test_notice_draft_edit_publish_and_immutability(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """C-01, AC-06-18"""
    _, platform, _, admin, _ = world
    try:
        h = platform.headers()
        listed = (await client.get(f"{API}/consent-notices", headers=admin.headers())).json()["items"]
        assert [n["version"] for n in listed if n["purpose"] == PURPOSE] == [1]
        draft = await client.post(
            f"{API}/consent-notices", json={"purpose": PURPOSE, "text": "Version two text"}, headers=h
        )
        assert (
            draft.status_code == 201 and draft.json()["version"] == 2 and draft.json()["published"] is False
        )
        assert (
            await client.post(f"{API}/consent-notices", json={"purpose": PURPOSE, "text": "again"}, headers=h)
        ).status_code == 409
        nid = draft.json()["id"]
        r = await client.patch(f"{API}/consent-notices/{nid}", json={"text": "Edited"}, headers=h)
        assert r.status_code == 200 and r.json()["text"] == "Edited"
        for who in (admin,):
            assert (
                await client.post(f"{API}/consent-notices/{nid}/publish", json={}, headers=who.headers())
            ).status_code == 403
            assert (
                await client.post(
                    f"{API}/consent-notices", json={"purpose": PURPOSE, "text": "x"}, headers=who.headers()
                )
            ).status_code == 403
        r = await client.post(f"{API}/consent-notices/{nid}/publish", json={}, headers=h)
        assert r.status_code == 200 and r.json()["published"] is True
        assert (
            await client.patch(f"{API}/consent-notices/{nid}", json={"text": "Late"}, headers=h)
        ).status_code == 409
        assert (
            await client.patch(f"{API}/consent-notices/{uuid4()}", json={"text": "x"}, headers=h)
        ).status_code == 404
        # Version 1 is superseded: new consent must name version 2 (AC-05-12).
        bad = await client.post(
            f"{API}/me/privacy/consent",
            json={"purpose": PURPOSE, "notice_version": 1},
            headers=admin.headers(),
        )
        assert bad.status_code == 422
        await give_consent_v(client, admin, 2)
        assert (
            await su.fetchval(
                "SELECT count(*) FROM audit_log WHERE entity_id=$1 AND action LIKE 'consent_notice.%'",
                __import__("uuid").UUID(nid),
            )
            >= 2
        )
    finally:
        await set_notice(su, True)


async def give_consent_v(client: httpx.AsyncClient, who: Person, version: int) -> None:
    r = await client.post(
        f"{API}/me/privacy/consent",
        json={"purpose": PURPOSE, "notice_version": version},
        headers=who.headers(),
    )
    assert r.status_code == 204, r.text


# ---- consent and withdrawal ---------------------------------------------------------------------------


async def test_my_privacy_lists_consents_and_withdrawal_anonymises(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-05-14, 15"""
    org, _, _, admin, reporter = world
    await give_consent(client, reporter)
    items = (await client.get(f"{API}/me/privacy", headers=reporter.headers())).json()["items"]
    assert [(c["purpose"], c["notice_version"], c["withdrawn_at"]) for c in items] == [(PURPOSE, 1, None)]
    assert (
        await client.post(f"{API}/me/privacy/withdraw", json={"purpose": "nope"}, headers=reporter.headers())
    ).status_code == 409
    r = await client.post(
        f"{API}/me/privacy/withdraw",
        json={"purpose": PURPOSE, "reason": "Leaving"},
        headers=reporter.headers(),
    )
    assert r.status_code == 200 and r.json() == {"anonymised": True, "deferred": False}
    row = await su.fetchrow(
        "SELECT status, email_enc, email_hmac, phone_enc, password_hash FROM users WHERE id=$1", reporter.id
    )
    assert row is not None and row["status"] == "anonymised"
    assert row["email_enc"] is None and row["email_hmac"] is None and row["password_hash"] is None
    # The old token no longer works, and the admins are told (AC-05-15).
    assert (await client.get(f"{API}/me", headers=reporter.headers())).status_code == 401
    alias = await su.fetchval("SELECT alias FROM companies WHERE id=$1", org.company)
    signin = await client.post(
        f"{API}/auth/sign-in",
        json={
            "tier": "company",
            "alias": alias,
            "email": reporter.email,
            "password": "Correct-Horse-9-Battery",
        },
    )
    assert signin.status_code == 401
    assert (
        await su.fetchval("SELECT count(*) FROM notifications WHERE user_id=$1 AND type='privacy'", admin.id)
        == 1
    )
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action IN ('consent.withdraw','users.anonymise') AND "
            "entity_id=$1",
            reporter.id,
        )
        == 2
    )
    history = (await client.get(f"{API}/users/{reporter.id}/consent", headers=admin.headers())).json()[
        "items"
    ]
    assert history[0]["withdrawn_at"] and history[0]["withdrawn_by"] == str(reporter.id)


async def test_withdrawal_on_behalf_follows_the_tier_rules(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], seed: Seeder
) -> None:
    """AC-05-17"""
    _org, _, _group, admin, reporter = world
    await give_consent(client, reporter)
    other = await seed.org("o8.example")
    stranger = await seed.user("company", other)
    url = f"{API}/users/{reporter.id}/withdraw-consent"
    assert (
        await client.post(
            f"{API}/users/{admin.id}/withdraw-consent", json={"purpose": PURPOSE}, headers=reporter.headers()
        )
    ).status_code == 403
    assert (await client.post(url, json={"purpose": PURPOSE}, headers=stranger.headers())).status_code == 404
    assert (
        await client.get(f"{API}/users/{reporter.id}/consent", headers=stranger.headers())
    ).status_code == 404
    assert (
        await client.post(
            f"{API}/users/{uuid4()}/withdraw-consent", json={"purpose": PURPOSE}, headers=admin.headers()
        )
    ).status_code == 404


async def test_company_admin_withdraws_for_a_user_and_it_names_the_admin(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], su: asyncpg.Connection
) -> None:
    org, _, _, admin, _ = world
    victim = await Seeder(su).user("company", org, admin=False)
    await give_consent(client, victim)
    r = await client.post(
        f"{API}/users/{victim.id}/withdraw-consent", json={"purpose": PURPOSE}, headers=admin.headers()
    )
    assert r.status_code == 200 and r.json()["anonymised"] is True
    assert (
        await su.fetchval("SELECT withdrawn_by FROM consent_records WHERE person_id=$1", victim.id)
        == admin.id
    )
    name = await su.fetchval("SELECT name_enc FROM users WHERE id=$1", victim.id)
    assert b"Former" not in bytes(name)  # still encrypted


async def test_the_only_company_admin_may_withdraw_by_d011(
    client: httpx.AsyncClient, seed: Seeder, notice: None, su: asyncpg.Connection
) -> None:
    """D-011 (the draft AC-05-18 says refuse; the decision of record lets withdrawal win)."""
    org = await seed.org()
    only = await seed.user("company", org)
    await give_consent(client, only)
    r = await client.post(f"{API}/me/privacy/withdraw", json={"purpose": PURPOSE}, headers=only.headers())
    assert r.status_code == 200 and r.json()["anonymised"] is True


async def test_last_platform_admin_withdrawal_is_deferred_until_a_second_exists(
    client: httpx.AsyncClient, seed: Seeder, notice: None, su: asyncpg.Connection
) -> None:
    """C-04"""
    others = [
        r["id"] for r in await su.fetch("SELECT id FROM users WHERE tier='platform' AND status='active'")
    ]
    await su.execute("ALTER TABLE users DISABLE TRIGGER trg_keep_one_admin")
    await su.execute("UPDATE users SET status='inactive' WHERE id = ANY($1)", others)
    await su.execute("ALTER TABLE users ENABLE TRIGGER trg_keep_one_admin")
    sole = await seed.user("platform")
    try:
        await give_consent(client, sole)
        r = await client.post(f"{API}/me/privacy/withdraw", json={"purpose": PURPOSE}, headers=sole.headers())
        assert r.status_code == 200 and r.json() == {"anonymised": False, "deferred": True}
        assert await su.fetchval("SELECT status FROM users WHERE id=$1", sole.id) == "active"
    finally:
        await su.execute("UPDATE users SET status='active' WHERE id = ANY($1)", others)
        # Leave no withdrawn-but-waiting platform user behind: a later sign-up would complete it (C-04).
        await su.execute("SET session_replication_role=replica")
        await su.execute("DELETE FROM consent_records WHERE person_id=$1", sole.id)
        await su.execute("DELETE FROM refresh_tokens WHERE user_id=$1", sole.id)
        await su.execute("DELETE FROM user_preferences WHERE user_id=$1", sole.id)
        await su.execute("DELETE FROM users WHERE id=$1", sole.id)
        await su.execute("SET session_replication_role=origin")


# ---- retention rules ---------------------------------------------------------------------------------


async def test_retention_rules_platform_sets_others_cannot(
    client: httpx.AsyncClient,
    world: tuple[Org, Person, Person, Person, Person],
    su: asyncpg.Connection,
    clean_rules: None,
) -> None:
    """AC-05-22, 24"""
    _, platform, group, admin, _ = world
    assert (await client.get(f"{API}/retention-rules", headers=admin.headers())).status_code == 403
    listing = (await client.get(f"{API}/retention-rules", headers=platform.headers())).json()
    assert listing["unset_count"] == 8 and all(i["years"] is None for i in listing["items"])
    body = {"years": 8, "end_action": "anonymise"}
    for who in (group, admin):
        assert (
            await client.put(f"{API}/retention-rules/claims", json=body, headers=who.headers())
        ).status_code == 403
    for bad in ({"years": 0, "end_action": "anonymise"}, {"years": 8, "end_action": "burn"}, {"years": 8}):
        assert (
            await client.put(f"{API}/retention-rules/claims", json=bad, headers=platform.headers())
        ).status_code == 422
    assert (
        await client.put(f"{API}/retention-rules/nothing", json=body, headers=platform.headers())
    ).status_code == 422
    r = await client.put(f"{API}/retention-rules/claims", json=body, headers=platform.headers())
    assert r.status_code == 200 and r.json() == {"record_type": "claims", **body}
    assert (await client.get(f"{API}/retention-rules", headers=platform.headers())).json()["unset_count"] == 7
    assert await su.fetchval("SELECT count(*) FROM audit_log WHERE action='retention_rule.set'") >= 1


# ---- DPDP checks (section 14) ------------------------------------------------------------------------


async def test_raw_dump_has_no_clear_text_personal_data(
    client: httpx.AsyncClient, world: tuple[Org, Person, Person, Person, Person], su: asyncpg.Connection
) -> None:
    """AC-05-20"""
    _, _, _, admin, _ = world
    body = {
        "name": "Zubin Quasimodo",
        "email": "zubin.quasimodo@acme.example",
        "phone": "+91 99887 76655",
        "consent": CONSENT,
    }
    assert (await client.post(f"{API}/users", json=body, headers=admin.headers())).status_code == 201
    rows = await su.fetch("SELECT * FROM users")
    dump = b" ".join(str(dict(r)).encode() for r in rows)
    for needle in (b"Zubin", b"Quasimodo", b"zubin.quasimodo", b"99887"):
        assert needle not in dump
    audits = await su.fetch("SELECT before, after FROM audit_log")
    blob = " ".join(str(dict(r)) for r in audits)
    assert "zubin" not in blob.lower() and "99887" not in blob
    r = await su.fetchval(
        "SELECT count(*) FROM users WHERE email_hmac=$1", email_hmac("zubin.quasimodo@acme.example")
    )
    assert r == 1


async def test_keys_are_per_scope_and_do_not_cross_decrypt(seed: Seeder) -> None:
    """AC-05-21"""
    a, b = await seed.org(), await seed.org("b.example")
    ka = await seed.cipher("company", a.company)
    kb = await seed.cipher("company", b.company)
    kp = await seed.cipher("platform", PLATFORM_SCOPE_ID)
    token = ka.encrypt("name", "Secret Name")
    assert ka.decrypt("name", token) == "Secret Name"
    for other in (kb, kp):
        assert isinstance(other, FieldCipher)
        with pytest.raises(Exception):  # noqa: B017
            other.decrypt("name", token)
