"""Access tokens (JWT, 15 minutes), refresh tokens (random, stored hashed) and the refresh cookie."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast, get_args
from uuid import UUID, uuid4

import jwt
from fastapi import Response

from app.core.config import Settings, get_settings
from app.core.context import Tier

ALGORITHM = "HS256"  # pinned: never taken from the token header
ISSUER = "insure-it-api"
AUDIENCE = "insure-it-web"
REFRESH_COOKIE = "insureit_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"  # sent to the auth endpoints only
_REQUIRED = ("exp", "iat", "iss", "aud", "sub", "jti", "sid", "tier")


class TokenError(Exception):
    """Any reason a token is refused. The caller answers 401 without saying why."""


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: UUID
    session_id: UUID  # the refresh-token family this access token belongs to
    tier: Tier
    group_id: UUID | None
    company_id: UUID | None
    token_id: UUID
    issued_at: datetime
    expires_at: datetime


def issue_access_token(
    *,
    user_id: UUID,
    session_id: UUID,
    tier: Tier,
    group_id: UUID | None = None,
    company_id: UUID | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> str:
    s = settings or get_settings()
    issued = now or datetime.now(UTC)
    payload: dict[str, str | int] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": str(user_id),
        "sid": str(session_id),
        "tier": tier,
        "jti": str(uuid4()),
        "iat": int(issued.timestamp()),
        "exp": int((issued + timedelta(minutes=s.access_token_minutes)).timestamp()),
    }
    if group_id:
        payload["gid"] = str(group_id)
    if company_id:
        payload["cid"] = str(company_id)
    return jwt.encode(payload, s.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def _uuid(value: object) -> UUID:
    if not isinstance(value, str):
        raise TokenError("claim type")
    try:
        return UUID(value)
    except ValueError as exc:
        raise TokenError("claim format") from exc


def _optional_uuid(value: object) -> UUID | None:
    return None if value is None else _uuid(value)


def verify_access_token(
    token: str, *, settings: Settings | None = None, now: datetime | None = None
) -> AccessClaims:
    s = settings or get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != ALGORITHM:
            raise TokenError("algorithm")
        claims = jwt.decode(
            token,
            s.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": list(_REQUIRED), "verify_exp": False},  # expiry is checked below, against `now`
        )
    except jwt.PyJWTError as exc:
        raise TokenError("invalid") from exc
    exp, iat = claims["exp"], claims["iat"]
    if not isinstance(exp, int) or not isinstance(iat, int) or isinstance(exp, bool) or isinstance(iat, bool):
        raise TokenError("claim type")
    at = (now or datetime.now(UTC)).timestamp()
    if exp <= at:
        raise TokenError("expired")
    if iat > at + 30 or exp - iat > s.access_token_minutes * 60:
        raise TokenError("lifetime")
    tier = claims["tier"]
    if tier not in get_args(Tier):
        raise TokenError("tier")
    return AccessClaims(
        user_id=_uuid(claims["sub"]),
        session_id=_uuid(claims["sid"]),
        tier=cast(Tier, tier),
        group_id=_optional_uuid(claims.get("gid")),
        company_id=_optional_uuid(claims.get("cid")),
        token_id=_uuid(claims["jti"]),
        issued_at=datetime.fromtimestamp(iat, UTC),
        expires_at=datetime.fromtimestamp(exp, UTC),
    )


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str, *, settings: Settings | None = None) -> bytes:
    """Keyed SHA-256 for storage and lookup of refresh tokens, recovery codes and invite tokens.
    Deterministic so the hash can be looked up, keyed so a database copy alone cannot confirm a guess."""
    key = (settings or get_settings()).hmac_secret.get_secret_value().encode()
    return hmac.new(key, b"token:" + token.encode(), hashlib.sha256).digest()


def refresh_expiry(*, settings: Settings | None = None, now: datetime | None = None) -> datetime:
    s = settings or get_settings()
    return (now or datetime.now(UTC)) + timedelta(days=s.refresh_token_days)


def set_refresh_cookie(response: Response, token: str, *, settings: Settings | None = None) -> None:
    s = settings or get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=s.refresh_token_days * 86400,
        path=REFRESH_COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, secure=True, httponly=True, samesite="strict"
    )


