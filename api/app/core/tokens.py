"""JWTs (access 15 minutes, mfa_pending 5 minutes), refresh tokens (random, stored hashed), refresh cookie.

Tokens carry identifiers only (user, session, type). Tier, group, company, roles and plants are loaded
from the database on every request and never taken from the token."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, get_args
from uuid import UUID, uuid4

import jwt
from fastapi import Response

from app.core.config import Settings, get_settings

ALGORITHM = "HS256"  # pinned: never taken from the token header
ISSUER = "insure-it-api"
AUDIENCE = "insure-it-web"
TokenType = Literal["access", "mfa_pending", "password_change"]
MFA_PENDING_MINUTES = 5  # also the life of a password_change challenge
REFRESH_COOKIE = "__Host-rt"  # the prefix makes browsers insist on Secure, Path=/ and no Domain
_REQUIRED = ("exp", "iat", "iss", "aud", "sub", "sid", "typ", "jti")
_CLOCK_SKEW_SECONDS = 30


class TokenError(Exception):
    """Any reason a token is refused. The caller answers 401 without saying why."""


@dataclass(frozen=True, slots=True)
class TokenClaims:
    user_id: UUID
    session_id: UUID
    typ: TokenType
    token_id: UUID
    issued_at: datetime
    expires_at: datetime


def issue_token(
    *,
    user_id: UUID,
    session_id: UUID,
    typ: TokenType = "access",
    settings: Settings | None = None,
    now: datetime | None = None,
) -> str:
    """`access` lives access_token_minutes (15). `mfa_pending` is the step-one token: 5 minutes, and
    accepted only by the MFA routes."""
    s = settings or get_settings()
    issued = now or datetime.now(UTC)
    minutes = s.access_token_minutes if typ == "access" else MFA_PENDING_MINUTES
    payload: dict[str, str | int] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": typ,
        "jti": str(uuid4()),
        "iat": int(issued.timestamp()),
        "exp": int((issued + timedelta(minutes=minutes)).timestamp()),
    }
    return jwt.encode(payload, s.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def _uuid(value: object) -> UUID:
    if not isinstance(value, str):
        raise TokenError("claim type")
    try:
        return UUID(value)
    except ValueError as exc:
        raise TokenError("claim format") from exc


def _int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TokenError("claim type")
    return value


def verify_token(
    token: str, expected: TokenType, *, settings: Settings | None = None, now: datetime | None = None
) -> TokenClaims:
    """Every route states the type it accepts: `access` for normal routes, `mfa_pending` for MFA routes."""
    s = settings or get_settings()
    try:
        if jwt.get_unverified_header(token).get("alg") != ALGORITHM:
            raise TokenError("algorithm")
        claims = jwt.decode(
            token,
            s.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            # Expiry is checked below against `now`, so tests and callers can pin the clock.
            options={"require": list(_REQUIRED), "verify_exp": False, "verify_iat": False},
        )
    except jwt.PyJWTError as exc:
        raise TokenError("invalid") from exc
    typ = claims["typ"]
    if typ not in get_args(TokenType) or typ != expected:
        raise TokenError("type")
    exp, iat = _int(claims["exp"]), _int(claims["iat"])
    at = (now or datetime.now(UTC)).timestamp()
    limit = (s.access_token_minutes if typ == "access" else MFA_PENDING_MINUTES) * 60
    if exp <= at:
        raise TokenError("expired")
    if iat > at + _CLOCK_SKEW_SECONDS or exp - iat > limit:
        raise TokenError("lifetime")
    return TokenClaims(
        user_id=_uuid(claims["sub"]),
        session_id=_uuid(claims["sid"]),
        typ=expected,
        token_id=_uuid(claims["jti"]),
        issued_at=datetime.fromtimestamp(iat, UTC),
        expires_at=datetime.fromtimestamp(exp, UTC),
    )


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)  # 32 random bytes


def hash_token(token: str, *, settings: Settings | None = None) -> bytes:
    """Keyed SHA-256 (HMAC) for storing and looking up refresh tokens, recovery codes and invite tokens.
    Deterministic so the hash can be looked up; keyed so a database copy alone cannot confirm a guess."""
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
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )  # no domain: host-only


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path="/", secure=True, httponly=True, samesite="strict")


def origin_matches(origin: str | None, settings: Settings | None = None) -> bool:
    """Exact Origin check for the refresh and sign-out routes (cross-site call defence)."""
    return origin is not None and origin == (settings or get_settings()).app_origin
