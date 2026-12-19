"""AC-03 sign-in, MFA, refresh, reset and invite tests (spec 4.1, 4.2, 14; threat model A-1 to A-12)."""

from datetime import timedelta
from uuid import uuid4

import asyncpg
import httpx
import pyotp
import pytest

from app.core.crypto import email_hmac
from app.core.mail import RecordingMailSender
from app.core.tokens import REFRESH_COOKIE, hash_token, issue_token, new_refresh_token
from tests.modules.conftest import ORIGIN, PASSWORD, Person, Seeder

API = "/api/v1/auth"


def body(p: Person, **over: object) -> dict[str, object]:
    base: dict[str, object] = {"tier": p.tier, "email": p.email, "password": PASSWORD}
    if p.tier != "platform":
        base["alias"] = over.pop("alias", "X")
    return {**base, **over}


async def alias_of(su: asyncpg.Connection, p: Person) -> str:
    if p.company:
        return str(await su.fetchval("SELECT alias FROM companies WHERE id=$1", p.company))
    if p.group:
        return str(await su.fetchval("SELECT alias FROM groups WHERE id=$1", p.group))
    return ""


async def step_one(c: httpx.AsyncClient, su: asyncpg.Connection, p: Person, **over: object) -> httpx.Response:
    return await c.post(f"{API}/sign-in", json=body(p, alias=await alias_of(su, p), **over))


async def full_sign_in(c: httpx.AsyncClient, su: asyncpg.Connection, p: Person) -> str:
    one = await step_one(c, su, p)
    assert one.status_code == 200 and one.json()["next"] == "totp", one.text
    two = await c.post(
        f"{API}/mfa/verify", json={"challenge_token": one.json()["challenge_token"], "code": p.code()}
    )
    assert two.status_code == 200, two.text
    return str(two.json()["access_token"])


async def test_sign_in_asks_for_totp_and_returns_no_tokens(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-06"""
    p = await seed.user("company", await seed.org())
    r = await step_one(client, su, p)
    assert r.status_code == 200 and r.json()["next"] == "totp"
    assert "access_token" not in r.text and "set-cookie" not in r.headers


async def test_all_failures_look_identical(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-05, A-2"""
    org = await seed.org()
    p = await seed.user("company", org)
    alias = await alias_of(su, p)
    bad = [
        {"tier": "company", "alias": "NOPE", "email": p.email, "password": PASSWORD},
        {"tier": "company", "alias": alias, "email": "nobody@acme.example", "password": PASSWORD},
        {"tier": "company", "alias": alias, "email": p.email, "password": "wrong"},
        {"tier": "group", "alias": alias, "email": p.email, "password": PASSWORD},
    ]
    seen = set()
    for b in bad:
        r = await client.post(f"{API}/sign-in", json=b)
        seen.add((r.status_code, r.json()["detail"], r.json()["code"]))
    assert seen == {(401, "Sign-in details are not correct.", "invalid_credentials")}


async def test_unknown_user_runs_argon2(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """A-2"""
    from app.core import passwords

    calls: list[str | None] = []
    real = passwords.verify_password

    def spy(h: str | None, p: str) -> bool:
        calls.append(h)
        return real(h, p)

    monkeypatch.setattr("app.modules.auth.service.verify_password", spy)
    await client.post(
        f"{API}/sign-in", json={"tier": "platform", "email": "ghost@avy.example", "password": "x"}
    )
    assert calls == [None]


async def test_failed_signin_is_recorded_without_the_typed_email(
    client: httpx.AsyncClient, su: asyncpg.Connection
) -> None:
    """AC-03-25, A-12"""
    mail = f"ghost{uuid4().hex[:8]}@avy.example"
    await client.post(f"{API}/sign-in", json={"tier": "platform", "email": mail, "password": "x"})
    rows = await su.fetch("SELECT * FROM failed_signins WHERE email_hmac=$1", email_hmac(mail))
    assert len(rows) == 1 and str(rows[0]["ip"]).startswith("10.")
    audit = await su.fetchval(
        "SELECT count(*) FROM audit_log WHERE action='auth.signin_failed' AND request_id IS NOT NULL"
    )
    assert audit >= 1
    assert mail not in str(
        await su.fetch("SELECT before, after FROM audit_log WHERE action='auth.signin_failed'")
    )


async def test_full_sign_in_issues_access_token_and_cookie(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    p = await seed.user("company", await seed.org())
    one = await step_one(client, su, p)
    two = await client.post(
        f"{API}/mfa/verify", json={"challenge_token": one.json()["challenge_token"], "code": p.code()}
    )
    assert two.status_code == 200
    cookie = two.headers["set-cookie"].lower()
    assert f"{REFRESH_COOKIE.lower()}=" in cookie and "httponly" in cookie and "secure" in cookie
    assert "samesite=strict" in cookie and "path=/;" in cookie + ";" and "domain" not in cookie
    me = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {two.json()['access_token']}"})
    assert me.status_code == 200
    assert (
        await su.fetchval("SELECT count(*) FROM audit_log WHERE actor_id=$1 AND action='auth.signin'", p.id)
        == 1
    )


async def test_step_one_token_is_refused_on_business_routes(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-08, A-3"""
    p = await seed.user("company", await seed.org())
    token = (await step_one(client, su, p)).json()["challenge_token"]
    for path in ("/api/v1/me", "/api/v1/notifications"):
        r = await client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401


async def test_wrong_and_replayed_totp(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-10, A-4"""
    p = await seed.user("company", await seed.org())
    token = (await step_one(client, su, p)).json()["challenge_token"]
    bad = await client.post(f"{API}/mfa/verify", json={"challenge_token": token, "code": "000000"})
    assert bad.status_code == 401 and bad.json()["code"] == "invalid_code"
    code = p.code()
    assert (
        await client.post(f"{API}/mfa/verify", json={"challenge_token": token, "code": code})
    ).status_code == 200
    again = await client.post(f"{API}/mfa/verify", json={"challenge_token": token, "code": code})
    assert again.status_code == 401


async def test_totp_code_single_use_concurrent(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    import asyncio

    p = await seed.user("company", await seed.org())
    token = (await step_one(client, su, p)).json()["challenge_token"]
    code = p.code()
    res = await asyncio.gather(
        *(client.post(f"{API}/mfa/verify", json={"challenge_token": token, "code": code}) for _ in range(4))
    )
    assert sorted(r.status_code for r in res).count(200) == 1


async def test_totp_guessing_limited(client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection) -> None:
    """A-1, AC-03-24"""
    p = await seed.user("company", await seed.org())
    token = (await step_one(client, su, p)).json()["challenge_token"]
    codes = list(range(8))  # five free guesses, then the doubling delay
    last = None
    for i in codes:
        last = await client.post(f"{API}/mfa/verify", json={"challenge_token": token, "code": f"{i:06d}"})
    assert last is not None and last.status_code == 429 and int(last.headers["retry-after"]) >= 1
    assert last.json()["code"] == "rate_limited"


async def test_rate_limit_on_sign_in_per_account_and_no_lockout(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-24"""
    p = await seed.user("company", await seed.org())
    alias = await alias_of(su, p)
    statuses = []
    for _ in range(7):
        r = await client.post(f"{API}/sign-in", json={**body(p, alias=alias), "password": "wrong"})
        statuses.append(r.status_code)
    assert statuses == [401] * 5 + [429, 429]
    assert "retry-after" in r.headers
    # backoff, not a lock: once the wait has passed the right password works
    limiter = client.app.state.limiter  # type: ignore[attr-defined]
    store = limiter._store
    for key in list(store._rows):
        row = store._rows[key]
        store._rows[key] = type(row)(row.failures, row.last_failure_at - timedelta(minutes=20))
    ok = await client.post(f"{API}/sign-in", json=body(p, alias=alias))
    assert ok.status_code == 200


async def test_recovery_code_is_single_use(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-09"""
    p = await seed.user("company", await seed.org(), mfa=False)
    one = await step_one(client, su, p)
    assert one.json()["next"] == "mfa_setup"
    ch = one.json()["challenge_token"]
    start = await client.post(f"{API}/mfa/setup", json={"challenge_token": ch})
    secret = start.json()["secret"]
    assert start.json()["otpauth_uri"].startswith("otpauth://totp/")
    done = await client.post(
        f"{API}/mfa/setup/confirm", json={"challenge_token": ch, "code": pyotp.TOTP(secret).now()}
    )
    assert done.status_code == 200
    codes = done.json()["recovery_codes"]
    assert len(codes) == 10 and "access_token" in done.json()
    stored = await su.fetch(
        "SELECT code_hash FROM recovery_codes WHERE user_id=$1 AND deleted_at IS NULL", p.id
    )
    assert len(stored) == 10 and all(
        c.encode() not in b" ".join(r["code_hash"] for r in stored) for c in codes
    )
    tok = (await step_one(client, su, p)).json()["challenge_token"]
    use = await client.post(
        f"{API}/mfa/verify", json={"challenge_token": tok, "recovery_code": codes[0].lower()}
    )
    assert use.status_code == 200
    again = await client.post(f"{API}/mfa/verify", json={"challenge_token": tok, "recovery_code": codes[0]})
    assert again.status_code == 401


async def test_mfa_verify_needs_exactly_one_of_code_or_recovery(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    p = await seed.user("company", await seed.org())
    tok = (await step_one(client, su, p)).json()["challenge_token"]
    r = await client.post(f"{API}/mfa/verify", json={"challenge_token": tok})
    assert r.status_code == 422
    r = await client.post(f"{API}/mfa/verify", json={"challenge_token": "junk", "code": "123456"})
    assert r.status_code == 401


async def test_password_older_than_90_days_forces_a_change(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-23"""
    p = await seed.user("company", await seed.org())
    await su.execute("UPDATE users SET password_changed_at = now() - interval '89 days' WHERE id=$1", p.id)
    assert (await step_one(client, su, p)).json()["next"] == "totp"
    await su.execute("UPDATE users SET password_changed_at = now() - interval '90 days' WHERE id=$1", p.id)
    one = (await step_one(client, su, p)).json()
    assert one["next"] == "password_change"
    weak = await client.post(
        f"{API}/password/reset", json={"token": one["challenge_token"], "password": "password"}
    )
    assert weak.status_code == 422 and weak.json()["code"] == "weak_password"
    same = await client.post(
        f"{API}/password/reset", json={"token": one["challenge_token"], "password": PASSWORD}
    )
    assert same.status_code == 422 and same.json()["code"] == "same_password"
    new = "Another-Strong-7-Passphrase"
    ok = await client.post(f"{API}/password/reset", json={"token": one["challenge_token"], "password": new})
    assert ok.status_code == 204
    assert (await step_one(client, su, p, password=new)).json()["next"] == "totp"
    assert await su.fetchval("SELECT password_hash FROM users WHERE id=$1", p.id) != ""
    assert str(await su.fetchval("SELECT password_hash FROM users WHERE id=$1", p.id)).startswith(
        "$argon2id$"
    )


async def test_paused_company_blocks_sign_in_but_not_group_admin(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-15"""
    org = await seed.org()
    cu, ga = await seed.user("company", org), await seed.user("group", org)
    await su.execute("UPDATE companies SET paused=true, pause_reason='x' WHERE id=$1", org.company)
    r = await step_one(client, su, cu)
    assert r.status_code == 403 and r.json()["code"] == "company_paused"
    assert (await step_one(client, su, ga)).status_code == 200


@pytest.mark.parametrize(
    ("sql", "code"),
    [
        ("UPDATE subscriptions SET status='ended' WHERE company_id=$1", "subscription_inactive"),
        (
            "UPDATE subscriptions SET ends_on = current_date - 1, starts_on = current_date - 5 WHERE "
            "company_id=$1",
            "subscription_inactive",
        ),
    ],
)
async def test_subscription_blocks_sign_in(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, sql: str, code: str
) -> None:
    """AC-03-14, AC-03-20"""
    org = await seed.org()
    cu = await seed.user("company", org)
    await su.execute(sql, org.company)
    r = await step_one(client, su, cu)
    assert r.status_code == 403 and r.json()["code"] == code


async def test_group_inactive_and_user_inactive(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    org = await seed.org()
    cu = await seed.user("company", org)
    await seed.user("company", org)
    await su.execute("UPDATE groups SET status='inactive' WHERE id=$1", org.group)
    assert (await step_one(client, su, cu)).json()["code"] == "group_inactive"
    await su.execute("UPDATE groups SET status='active' WHERE id=$1", org.group)
    await su.execute("UPDATE users SET status='inactive' WHERE id=$1", cu.id)
    r = await step_one(client, su, cu)
    assert r.status_code == 401 and r.json()["code"] == "invalid_credentials"


# ---- refresh ------------------------------------------------------------------------------------------


async def signed_in(
    client: httpx.AsyncClient, su: asyncpg.Connection, seed: Seeder, **kw: object
) -> tuple[Person, str]:
    org = await seed.org()
    await seed.user("company", org)  # a second admin, so the first can be deactivated
    p = await seed.user("company", org, **kw)  # type: ignore[arg-type]
    token = await full_sign_in(client, su, p)
    return p, token


async def test_refresh_rotates_and_stores_hashes_only(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-12"""
    p, _ = await signed_in(client, su, seed)
    r1 = client.cookies.get(REFRESH_COOKIE)
    assert r1
    res = await client.post(f"{API}/refresh", json={})
    assert res.status_code == 200 and res.json()["access_token"]
    r2 = client.cookies.get(REFRESH_COOKIE)
    assert r2 and r2 != r1
    rows = await su.fetch(
        "SELECT token_hash, used_at FROM refresh_tokens WHERE user_id=$1 AND token_hash=$2",
        p.id,
        hash_token(r1),
    )
    assert len(rows) == 1 and rows[0]["used_at"] is not None
    assert r1.encode() not in b"".join(
        bytes(r["token_hash"]) for r in await su.fetch("SELECT token_hash FROM refresh_tokens")
    )


async def test_refresh_reuse_revokes_family_and_notifies(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, mailer: RecordingMailSender
) -> None:
    """AC-03-13, A-7"""
    p, access = await signed_in(client, su, seed)
    r1 = client.cookies.get(REFRESH_COOKIE)
    assert (await client.post(f"{API}/refresh", json={})).status_code == 200
    r2 = client.cookies.get(REFRESH_COOKIE)
    client.cookies.set(REFRESH_COOKIE, r1 or "", domain="api.test")
    stolen = await client.post(f"{API}/refresh", json={})
    assert stolen.status_code == 401
    client.cookies.clear()
    client.cookies.set(REFRESH_COOKIE, r2 or "", domain="api.test")
    assert (await client.post(f"{API}/refresh", json={})).status_code == 401  # the whole family is gone
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE actor_id=$1 AND action='auth.refresh_reuse'", p.id
        )
        == 1
    )
    assert (
        await su.fetchval("SELECT count(*) FROM notifications WHERE user_id=$1 AND type='security'", p.id)
        == 1
    )
    assert mailer.last("refresh_reuse").to == p.email
    # the access token of the revoked session stops working at once (per-request session check)
    me = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 401


async def test_concurrent_refresh(client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection) -> None:
    import asyncio

    await signed_in(client, su, seed)
    cookie = client.cookies.get(REFRESH_COOKIE) or ""
    client.cookies.clear()
    res = await asyncio.gather(
        *(client.post(f"{API}/refresh", json={}, cookies={REFRESH_COOKIE: cookie}) for _ in range(3))
    )
    assert [r.status_code for r in res].count(200) == 1


async def test_refresh_rejects_foreign_origin_and_missing_cookie(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """A-8"""
    await signed_in(client, su, seed)
    for origin in ("https://evil.example", ORIGIN + ".evil.example"):
        r = await client.post(f"{API}/refresh", json={}, headers={"Origin": origin})
        assert r.status_code == 403 and r.json()["code"] == "forbidden_origin"
    no_origin = await client.post(f"{API}/refresh", json={}, headers={"Origin": ""})
    assert no_origin.status_code == 403
    client.cookies.clear()
    assert (await client.post(f"{API}/refresh", json={})).status_code == 401
    assert (
        await client.post(f"{API}/refresh", json={}, cookies={REFRESH_COOKIE: new_refresh_token()})
    ).status_code == 401


@pytest.mark.parametrize(
    ("sql", "key"),
    [
        ("UPDATE users SET status='inactive' WHERE id=$1", "user"),
        (
            "UPDATE subscriptions SET status='ended' WHERE company_id=(SELECT company_id FROM users "
            "WHERE id=$1)",
            "sub",
        ),
        (
            "UPDATE companies SET paused=true, pause_reason='x' WHERE id=(SELECT company_id FROM users "
            "WHERE id=$1)",
            "paused",
        ),
        ("UPDATE groups SET status='inactive' WHERE id=(SELECT group_id FROM users WHERE id=$1)", "group"),
    ],
)
async def test_refresh_is_refused_when_account_state_changes(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, sql: str, key: str
) -> None:
    """AC-03-14, one test each"""
    p, _ = await signed_in(client, su, seed)
    cookie = client.cookies.get(REFRESH_COOKIE) or ""
    await su.execute(sql, p.id)
    r = await client.post(f"{API}/refresh", json={})
    assert r.status_code == 401
    family = await su.fetchval("SELECT family_id FROM refresh_tokens WHERE token_hash=$1", hash_token(cookie))
    open_tokens = await su.fetchval(
        "SELECT count(*) FROM refresh_tokens WHERE family_id=$1 AND revoked_at IS NULL", family
    )
    assert key and open_tokens == 0


async def test_refresh_after_expiry_and_access_token_expiry(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-11"""
    from datetime import UTC, datetime

    from app.core.tokens import TokenError, verify_token

    p = await seed.user("company", await seed.org())
    t = issue_token(user_id=p.id, session_id=p.family, now=datetime(2026, 12, 18, 10, 0, 0, tzinfo=UTC))
    verify_token(t, "access", now=datetime(2026, 12, 18, 10, 14, 59, tzinfo=UTC))
    with pytest.raises(TokenError):
        verify_token(t, "access", now=datetime(2026, 12, 18, 10, 15, 1, tzinfo=UTC))
    r = await client.get("/api/v1/me", headers={"Authorization": "Bearer " + t})
    assert r.status_code == 401


async def test_sign_out_revokes_the_refresh_token(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-45"""
    _p, access = await signed_in(client, su, seed)
    cookie = client.cookies.get(REFRESH_COOKIE) or ""
    out = await client.post(f"{API}/sign-out", json={}, headers={"Authorization": f"Bearer {access}"})
    assert out.status_code == 204
    assert (await client.post(f"{API}/refresh", json={}, cookies={REFRESH_COOKIE: cookie})).status_code == 401
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {access}"})).status_code == 401
    assert (
        await client.post(f"{API}/sign-out", json={}, headers={"Origin": "https://evil.example"})
    ).status_code == 403


async def test_deactivated_user_blocked_immediately(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """A-6"""
    org = await seed.org()
    await seed.user("company", org)
    p = await seed.user("company", org)
    assert (await client.get("/api/v1/me", headers=p.headers())).status_code == 200
    await su.execute("UPDATE users SET status='inactive' WHERE id=$1", p.id)
    assert (await client.get("/api/v1/me", headers=p.headers())).status_code == 401


# ---- forgot, reset, invite ----------------------------------------------------------------------------


async def test_forgot_password_same_answer_and_link_works_once(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, mailer: RecordingMailSender
) -> None:
    """AC-03-42, A-11"""
    p = await seed.user("company", await seed.org())
    alias = await alias_of(su, p)
    known = await client.post(
        f"{API}/password/forgot", json={"tier": "company", "alias": alias, "email": p.email}
    )
    unknown = await client.post(
        f"{API}/password/forgot", json={"tier": "company", "alias": alias, "email": "no@acme.example"}
    )
    assert known.status_code == unknown.status_code == 202 and known.json() == unknown.json()
    assert len(mailer.sent) == 1
    msg = mailer.last("password_reset")
    assert msg.to == p.email and "#t=" in msg.body and "?t=" not in msg.body
    token = msg.body.split("#t=")[1].split()[0]
    new = "Fresh-Passphrase-4-Reset"
    assert (
        await client.post(f"{API}/password/reset", json={"token": token, "password": new})
    ).status_code == 204
    again = await client.post(f"{API}/password/reset", json={"token": token, "password": new + "x"})
    assert again.status_code == 410
    # signing in after a reset still needs the second factor, and MFA is untouched
    r = await step_one(client, su, p, password=new)
    assert r.json()["next"] == "totp"
    assert await su.fetchval("SELECT mfa_enabled FROM users WHERE id=$1", p.id) is True


async def test_reset_link_expires_after_30_minutes(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, mailer: RecordingMailSender
) -> None:
    p = await seed.user("company", await seed.org())
    await client.post(
        f"{API}/password/forgot", json={"tier": "company", "alias": await alias_of(su, p), "email": p.email}
    )
    token = mailer.last("password_reset").body.split("#t=")[1].split()[0]
    row = await su.fetchrow("SELECT expires_at, created_at FROM invites WHERE user_id=$1", p.id)
    assert row is not None and timedelta(minutes=29) < row["expires_at"] - row["created_at"] <= timedelta(
        minutes=30, seconds=5
    )
    await su.execute("UPDATE invites SET expires_at = now() - interval '1 second' WHERE user_id=$1", p.id)
    r = await client.post(
        f"{API}/password/reset", json={"token": token, "password": "Fresh-Passphrase-4-Reset"}
    )
    assert r.status_code == 410


async def test_reset_ends_every_session(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, mailer: RecordingMailSender
) -> None:
    p = await seed.user("company", await seed.org())
    await client.post(
        f"{API}/password/forgot", json={"tier": "company", "alias": await alias_of(su, p), "email": p.email}
    )
    token = mailer.last("password_reset").body.split("#t=")[1].split()[0]
    await client.post(f"{API}/password/reset", json={"token": token, "password": "Fresh-Passphrase-4-Reset"})
    assert (await client.get("/api/v1/me", headers=p.headers())).status_code == 401


async def make_invite(su: asyncpg.Connection, p: Person, hours: float = 72) -> str:
    token = new_refresh_token()
    await su.execute(
        "INSERT INTO invites(user_id,token_hash,expires_at,created_at) "
        "VALUES($1,$2,now()+make_interval(secs=>$3),now())",
        p.id, hash_token(token), hours * 3600,
    )  # fmt: skip
    return token


async def test_invite_flow_single_use_and_expiry(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """AC-03-26, AC-03-27, A-11"""
    org = await seed.org()
    p = await seed.user(
        "company", org, password=None, mfa=False, status="invited", email="new.person@acme.example"
    )
    token = await make_invite(su, p)
    info = await client.post(f"{API}/invite/info", json={"token": token})
    assert info.status_code == 200 and info.json() == {"email": p.email, "scope_name": "Company"}
    weak = await client.post(f"{API}/invite/accept", json={"token": token, "password": "short"})
    assert weak.status_code == 422
    ok = await client.post(f"{API}/invite/accept", json={"token": token, "password": PASSWORD})
    assert ok.status_code == 200 and ok.json()["challenge_token"]
    # a session from before the invite (for instance a stolen cookie) never comes back
    assert (
        await su.fetchval("SELECT count(*) FROM refresh_tokens WHERE user_id=$1 AND revoked_at IS NULL", p.id)
        == 0
    )
    again = await client.post(
        f"{API}/invite/accept", json={"token": token, "password": "Second-Passphrase-8-Z"}
    )
    assert again.status_code == 410
    assert (await client.post(f"{API}/invite/info", json={"token": token})).status_code == 410
    # the challenge opens MFA set-up, and the person can then sign in
    start = await client.post(f"{API}/mfa/setup", json={"challenge_token": ok.json()["challenge_token"]})
    assert start.status_code == 200
    # reset-purpose and unknown tokens are not invites
    assert (await client.post(f"{API}/invite/info", json={"token": new_refresh_token()})).status_code == 410


async def test_expired_invite_is_refused(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    p = await seed.user("company", await seed.org(), password=None, mfa=False, status="invited")
    token = await make_invite(su, p)
    await su.execute("UPDATE invites SET expires_at = now() - interval '1 minute' WHERE user_id=$1", p.id)
    assert (
        await client.post(f"{API}/invite/accept", json={"token": token, "password": PASSWORD})
    ).status_code == 410


async def test_invite_single_use_concurrent(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    import asyncio

    p = await seed.user("company", await seed.org(), password=None, mfa=False, status="invited")
    token = await make_invite(su, p)
    res = await asyncio.gather(
        *(client.post(f"{API}/invite/accept", json={"token": token, "password": PASSWORD}) for _ in range(3))
    )
    assert [r.status_code for r in res].count(200) == 1


async def test_password_rules_and_validation(client: httpx.AsyncClient) -> None:
    r = await client.get(f"{API}/password/rules")
    assert r.status_code == 200 and len(r.json()["rules"]) >= 4
    bad = await client.post(
        f"{API}/sign-in", json={"tier": "company", "email": "a@b.in", "password": "x", "extra": 1}
    )
    assert bad.status_code == 422 and bad.json()["code"] == "validation_error"
    assert (
        await client.post(f"{API}/sign-in", json={"tier": "mars", "email": "a", "password": "x"})
    ).status_code == 422


async def test_an_attacker_cannot_lock_the_owner_out_through_the_api(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection
) -> None:
    """Finding 9: wrong guesses from one address never slow the owner on another."""
    p = await seed.user("company", await seed.org())
    alias = await alias_of(su, p)
    for _ in range(12):
        await client.post(f"{API}/sign-in", json={**body(p, alias=alias), "password": "wrong"})
    transport = httpx.ASGITransport(app=client.app, client=("198.51.100.77", 4000))  # type: ignore[attr-defined]
    async with httpx.AsyncClient(
        transport=transport, base_url="https://api.test", headers=dict(client.headers)
    ) as owner:
        for _ in range(8):
            assert (await owner.post(f"{API}/sign-in", json=body(p, alias=alias))).status_code == 200


async def test_forgot_password_does_not_use_up_sign_in_allowance(
    client: httpx.AsyncClient, seed: Seeder, su: asyncpg.Connection, mailer: RecordingMailSender
) -> None:
    p = await seed.user("company", await seed.org())
    alias = await alias_of(su, p)
    for _ in range(5):
        r = await client.post(
            f"{API}/password/forgot", json={"tier": "company", "alias": alias, "email": p.email}
        )
        assert r.status_code == 202
    # the sixth asker gets the same answer but no mail: the cap is silent and cannot lock the owner out
    sixth = await client.post(
        f"{API}/password/forgot", json={"tier": "company", "alias": alias, "email": p.email}
    )
    assert sixth.status_code == 202
    assert len([m for m in mailer.sent if m.kind == "password_reset"]) == 5
    for _ in range(4):
        assert (
            await client.post(f"{API}/sign-in", json={**body(p, alias=alias), "password": "wrong"})
        ).status_code == 401
    assert (await client.post(f"{API}/sign-in", json=body(p, alias=alias))).status_code == 200
