import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import DEV_SECRET, Settings
from app.core.tokens import (
    AUDIENCE,
    ISSUER,
    REFRESH_COOKIE,
    TokenError,
    hash_token,
    issue_token,
    new_refresh_token,
    origin_matches,
    set_refresh_cookie,
    verify_token,
)

S = Settings(env="test")
KEY = S.jwt_secret.get_secret_value()
UID, SID = uuid4(), uuid4()
NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


def forge(secret: str = KEY, alg: str = "HS256", **over: object) -> str:
    claims: dict[str, object] = {
        "iss": ISSUER, "aud": AUDIENCE, "sub": str(UID), "sid": str(SID), "typ": "access",
        "jti": str(uuid4()), "iat": int(NOW.timestamp()),
        "exp": int((NOW + timedelta(minutes=15)).timestamp()),
    }  # fmt: skip
    claims.update(over)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, secret, algorithm=alg)


def test_round_trip_carries_ids_only() -> None:
    t = issue_token(user_id=UID, session_id=SID, now=NOW)
    c = verify_token(t, "access", now=NOW + timedelta(minutes=14))
    assert (c.user_id, c.session_id, c.typ) == (UID, SID, "access")
    assert c.expires_at - c.issued_at == timedelta(minutes=15)
    payload = json.loads(base64.urlsafe_b64decode(t.split(".")[1] + "=="))
    assert set(payload) == {"iss", "aud", "sub", "sid", "typ", "jti", "iat", "exp"}


def test_expired_at_15_minutes() -> None:
    t = issue_token(user_id=UID, session_id=SID, now=NOW)
    with pytest.raises(TokenError):
        verify_token(t, "access", now=NOW + timedelta(minutes=15))


def test_alg_none_rejected() -> None:
    header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(
        json.dumps(
            {"iss": ISSUER, "aud": AUDIENCE, "sub": str(UID), "sid": str(SID), "typ": "access",
             "jti": str(uuid4()), "iat": int(NOW.timestamp()), "exp": int(NOW.timestamp()) + 900}
        ).encode()
    ).rstrip(b"=").decode()  # fmt: skip
    with pytest.raises(TokenError):
        verify_token(f"{header}.{body}.", "access", now=NOW)


@pytest.mark.parametrize(
    "token",
    [
        forge(aud="someone-else"),
        forge(iss="evil"),
        forge(secret="another-secret-that-is-long-enough-0123456789"),
        forge(alg="HS512"),
        forge(sub=None),
        forge(sid=None),
        forge(typ=None),
        forge(jti=None),
        forge(exp=None),
        forge(iat=None),
        forge(sub="not-a-uuid"),
        forge(typ="refresh"),
        forge(exp=int((NOW + timedelta(days=30)).timestamp())),  # lifetime beyond policy
        forge(
            iat=int((NOW + timedelta(hours=1)).timestamp()),
            exp=int((NOW + timedelta(hours=1, minutes=5)).timestamp()),
        ),
        forge(exp="9999999999"),
        "garbage",
        "",
    ],
)
def test_forged_or_malformed_rejected(token: str) -> None:
    with pytest.raises(TokenError):
        verify_token(token, "access", now=NOW)


def test_tampered_payload_rejected() -> None:
    h, _p, sig = issue_token(user_id=UID, session_id=SID, now=NOW).split(".")
    other = base64.urlsafe_b64encode(json.dumps({"sub": str(uuid4())}).encode()).rstrip(b"=").decode()
    with pytest.raises(TokenError):
        verify_token(f"{h}.{other}.{sig}", "access", now=NOW)


def test_mfa_pending_is_five_minutes_and_not_an_access_token() -> None:
    t = issue_token(user_id=UID, session_id=SID, typ="mfa_pending", now=NOW)
    assert verify_token(t, "mfa_pending", now=NOW + timedelta(minutes=4)).typ == "mfa_pending"
    with pytest.raises(TokenError):
        verify_token(t, "mfa_pending", now=NOW + timedelta(minutes=5))
    with pytest.raises(TokenError):
        verify_token(t, "access", now=NOW)
    access = issue_token(user_id=UID, session_id=SID, now=NOW)
    with pytest.raises(TokenError):
        verify_token(access, "mfa_pending", now=NOW)


def test_mfa_pending_cannot_be_stretched_to_fifteen_minutes() -> None:
    t = forge(typ="mfa_pending")  # signed with the right key but a 15-minute lifetime
    with pytest.raises(TokenError):
        verify_token(t, "mfa_pending", now=NOW)


def test_refresh_token_and_hash() -> None:
    a, b = new_refresh_token(), new_refresh_token()
    assert a != b and len(a) >= 43
    assert hash_token(a) == hash_token(a) and hash_token(a) != hash_token(b) and len(hash_token(a)) == 32
    other = Settings(env="test", hmac_secret=SecretStr("another-hmac-secret-0123456789abcdef"))
    assert hash_token(a, settings=other) != hash_token(a)


def test_cookie_attributes() -> None:
    app = FastAPI()

    @app.post("/c")
    async def c(response: Response) -> None:
        set_refresh_cookie(response, "tok", settings=S)

    raw = TestClient(app).post("/c").headers["set-cookie"]
    low = raw.lower()
    assert raw.startswith(f"{REFRESH_COOKIE}=tok") and REFRESH_COOKIE == "__Host-rt"
    assert "httponly" in low and "secure" in low and "samesite=strict" in low
    assert "path=/;" in low + ";" and "domain" not in low and "max-age=604800" in low


def test_origin_must_match_exactly() -> None:
    assert origin_matches(S.app_origin, S)
    assert not origin_matches(S.app_origin + ".evil.com", S)
    assert not origin_matches(None, S)


@pytest.mark.parametrize(
    "kw",
    [
        {"jwt_secret": SecretStr("short")},
        {"jwt_secret": SecretStr(DEV_SECRET)},
        {"hmac_secret": SecretStr("a" * 32), "jwt_secret": SecretStr("a" * 32)},
        {"app_origin": "http://app.example.in"},
        {"kms_key_id": ""},
    ],
)
def test_production_settings_fail_closed(kw: dict[str, object]) -> None:
    good: dict[str, object] = {
        "env": "production", "jwt_secret": SecretStr("j" * 40), "hmac_secret": SecretStr("h" * 40),
        "kms_key_id": "k", "app_origin": "https://app.example.in",
        "database_url": "postgresql+asyncpg://u@h/db?ssl=require",
        "worker_database_url": "postgresql+asyncpg://u@h/db?ssl=verify-full",
        "owner_database_url": "postgresql+asyncpg://u@h/db?ssl=require",
    }  # fmt: skip
    assert Settings(**good).env == "production"  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Settings(**{**good, **kw})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("database_url", "postgresql+asyncpg://u@h/db"),
        ("database_url", "postgresql+asyncpg://u@h/db?ssl=disable"),
        ("database_url", "postgresql+asyncpg://u@h/db?sslmode=require"),  # asyncpg does not read sslmode
        ("worker_database_url", "postgresql+asyncpg://u@h/db?ssl=prefer"),
        ("owner_database_url", "postgresql+asyncpg://u@h/db?ssl=true"),
    ],
)
def test_production_refuses_database_urls_without_a_verifiable_tls_mode(name: str, url: str) -> None:
    s = Settings(env="production", jwt_secret=SecretStr("j" * 40), hmac_secret=SecretStr("h" * 40),
                 kms_key_id="k", app_origin="https://app.example.in", **{name: url})  # type: ignore[arg-type]  # fmt: skip
    with pytest.raises(ValueError):
        s.require_tls(name)


def test_only_the_urls_a_process_uses_are_checked() -> None:
    s = Settings(env="production", jwt_secret=SecretStr("j" * 40), hmac_secret=SecretStr("h" * 40),
                 kms_key_id="k", app_origin="https://app.example.in",
                 database_url="postgresql+asyncpg://u@h/db?ssl=verify-full")  # fmt: skip
    s.require_tls("database_url")  # the API holds no owner URL and is not asked about it
    Settings(env="local").require_tls("database_url")  # no TLS needed outside production


def test_env_has_no_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INSUREIT_ENV")
    with pytest.raises(ValueError):
        Settings()
