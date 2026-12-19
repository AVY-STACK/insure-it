"""Sign-in, MFA, refresh rotation, sign-out, password reset and invites.

Rules kept here: every failed credential looks the same; the step-one token only opens the MFA routes;
a TOTP step is accepted once (atomic UPDATE); recovery codes and invite and reset links are single use
(atomic UPDATE); a reused refresh token revokes its whole family; a change of password ends every session.
Anything that must survive a refusal is committed before the refusal is raised.
"""

import ipaddress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit
from app.core.config import Settings, get_settings
from app.core.context import TenantContext, Tier
from app.core.crypto import email_hmac
from app.core.db import tenant_session
from app.core.errors import Problem
from app.core.keys import cipher_for, scope_of
from app.core.mail import MailMessage, MailSender
from app.core.mfa import (
    generate_recovery_codes,
    hash_recovery_code,
    new_totp_secret,
    provisioning_uri,
    verify_totp,
)
from app.core.passwords import hash_password, password_expired, validate_complexity, verify_password
from app.core.ratelimit import RateLimiter, enforce
from app.core.session import ClientInfo
from app.core.tokens import (
    TokenError,
    TokenType,
    hash_token,
    issue_token,
    new_refresh_token,
    refresh_expiry,
    verify_token,
)
from app.modules.auth.schemas import ChallengeResponse, MfaVerifyRequest, Next, SignInRequest

_ANON = TenantContext(user_id=None, tier=None)
INVITE_HOURS = 72
RESET_MINUTES = 30
GENERIC = "Sign-in details are not correct."
RULES = [
    "At least 12 characters and at most 128.",
    "At least one lowercase letter, one uppercase letter, one digit and one symbol.",
    "No run of four or more of the same character.",
    "Nothing common such as 'password' or 'welcome', and not part of your name or email.",
    "Different from your current password.",
]
_MESSAGES = {
    "too_short": "at least 12 characters",
    "too_long": "at most 128 characters",
    "needs_lowercase": "a lowercase letter",
    "needs_uppercase": "an uppercase letter",
    "needs_digit": "a digit",
    "needs_symbol": "a symbol",
    "repeated_characters": "no run of four identical characters",
    "too_common": "nothing common such as 'password'",
    "contains_personal_detail": "no part of your name or email",
}


def invalid_credentials() -> Problem:
    return Problem(401, "invalid_credentials", GENERIC)


def session_ended() -> Problem:
    return Problem(401, "session_ended", "Your session has ended. Sign in again.")


def now() -> datetime:
    return datetime.now(UTC)


def _ctx(
    user_id: UUID | None, tier: Tier | None, group: UUID | None, company: UUID | None, c: ClientInfo
) -> TenantContext:
    return TenantContext(user_id, tier, group, company, request_id=c.request_id, ip=c.ip)


async def user_context(user_id: UUID, client: ClientInfo) -> tuple[TenantContext, str]:
    """Tenant context of a person who has passed a step, read from the database (never from a token)."""
    async with tenant_session(_ANON) as s:
        row = (await s.execute(text("SELECT * FROM fn_auth_user(:u)"), {"u": user_id})).one_or_none()
    if row is None:
        raise invalid_credentials()
    return _ctx(user_id, cast(Tier, row.tier), row.group_id, row.company_id, client), row.status


def check_password_rules(password: str, personal: list[str]) -> None:
    problems = validate_complexity(password, personal=personal)
    if problems:
        need = ", ".join(_MESSAGES[p] for p in problems if p in _MESSAGES)
        raise Problem(422, "weak_password", f"The password needs: {need}.")


def check_origin(client: ClientInfo, settings: Settings | None = None) -> None:
    """Cross-site calls to the cookie routes: the Origin must be exactly the app origin."""
    if client.origin != (settings or get_settings()).app_origin:
        raise Problem(403, "forbidden_origin", "Request not allowed from this origin.")


async def _personal(s: AsyncSession, ctx: TenantContext) -> tuple[str, str]:
    """(email, name) of the signed-in person, decrypted."""
    row = (
        await s.execute(text("SELECT name_enc, email_enc FROM users WHERE id = :u"), {"u": ctx.user_id})
    ).one()
    assert ctx.tier is not None  # noqa: S101  # nosec B101
    scope, scope_id = scope_of(ctx.tier, ctx.group_id, ctx.company_id)
    cipher = await cipher_for(s, scope, scope_id)
    email = cipher.decrypt("email", bytes(row.email_enc)) if row.email_enc else ""
    return email, cipher.decrypt("name", bytes(row.name_enc))


@dataclass(frozen=True, slots=True)
class Secrets:
    password_hash: str | None
    totp_secret_enc: bytes | None


async def own_secrets(s: AsyncSession) -> Secrets:
    """The signed-in person's own hash and TOTP secret. No role can select these columns directly."""
    row = (await s.execute(text("SELECT * FROM fn_auth_own_secrets()"))).one()
    totp = bytes(row.totp_secret_enc) if row.totp_secret_enc is not None else None
    return Secrets(row.password_hash, totp)


def _inet(ip: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address(ip)) if ip else None
    except ValueError:
        return None


# ---- step one: password ----------------------------------------------------------------------------


async def sign_in(body: SignInRequest, client: ClientInfo, limiter: RateLimiter) -> ChallengeResponse:
    alias = "" if body.tier == "platform" else (body.alias or "").strip().upper()
    email = body.email.strip().lower()
    scope = alias or "platform"
    enforce(await limiter.reserve_signin(scope, email, client.ip))  # counted before the password is checked
    ehmac = email_hmac(email)
    async with tenant_session(_ANON) as s:
        found = (
            await s.execute(
                text("SELECT * FROM fn_auth_lookup(:t, :a, :h)"), {"t": body.tier, "a": alias, "h": ehmac}
            )
        ).one_or_none()
    ok = verify_password(found.password_hash if found else None, body.password)  # one argon2 run either way
    if not ok or found is None or found.status != "active":
        await limiter.signin_failed(scope, email, client.ip)
        async with tenant_session(_ANON) as s:
            await s.execute(
                text("SELECT fn_auth_record_failed_signin(:t, :a, :h, CAST(CAST(:ip AS text) AS inet))"),
                {"t": body.tier, "a": alias, "h": ehmac, "ip": _inet(client.ip)},
            )
            await write_audit(
                s, _ctx(None, None, None, None, client), action="auth.signin_failed", entity_type="users",
                after={"tier": body.tier},
            )  # fmt: skip
        raise invalid_credentials()
    async with tenant_session(_ANON) as s:
        state = (await s.execute(text("SELECT fn_auth_session_state(:u)"), {"u": found.user_id})).scalar_one()
    if state == "user_inactive":
        await limiter.signin_failed(scope, email, client.ip)
        raise invalid_credentials()
    await limiter.signin_succeeded(scope, email, client.ip)  # the password was right: clear the pair counter
    if state != "ok":
        raise Problem(403, state, "Access is not available for this account. Contact your administrator.")
    ctx = _ctx(found.user_id, body.tier, found.group_id, found.company_id, client)
    async with tenant_session(ctx) as s:
        u = (
            await s.execute(
                text("SELECT mfa_enabled, password_changed_at FROM users WHERE id = :u"), {"u": found.user_id}
            )
        ).one()
    if password_expired(u.password_changed_at):
        nxt: Next = "password_change"
    elif not u.mfa_enabled:
        nxt = "mfa_setup"
    else:
        nxt = "totp"
    typ: TokenType = "password_change" if nxt == "password_change" else "mfa_pending"
    token = issue_token(user_id=found.user_id, session_id=uuid4(), typ=typ)
    return ChallengeResponse(next=nxt, challenge_token=token)


# ---- step two: TOTP, recovery code, set-up ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Session:
    access_token: str
    refresh_token: str


async def _open_session(s: AsyncSession, ctx: TenantContext) -> Session:
    assert ctx.user_id is not None  # noqa: S101  # nosec B101
    family, refresh = uuid4(), new_refresh_token()
    await s.execute(
        text(
            "INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at) VALUES (:u, :f, :h, :e)"
        ),
        {"u": ctx.user_id, "f": family, "h": hash_token(refresh), "e": refresh_expiry()},
    )
    await s.execute(
        text("UPDATE users SET first_signin_at = coalesce(first_signin_at, now()) WHERE id = :u"),
        {"u": ctx.user_id},
    )
    await write_audit(s, ctx, action="auth.signin", entity_type="users", entity_id=ctx.user_id)
    return Session(issue_token(user_id=ctx.user_id, session_id=family), refresh)


async def _claim_step(s: AsyncSession, user_id: UUID, step: int) -> bool:
    """A time step is accepted once: the UPDATE only matches while the stored step is older."""
    done = await s.execute(
        text(
            "UPDATE users SET totp_last_step = :s WHERE id = :u"
            " AND (totp_last_step IS NULL OR totp_last_step < :s)"
        ),
        {"s": step, "u": user_id},
    )
    return bool(done.rowcount == 1)  # type: ignore[attr-defined]


async def _challenge(token: str) -> UUID:
    try:
        return verify_token(token, "mfa_pending").user_id
    except TokenError as exc:
        raise session_ended() from exc


async def _mfa_gate(user_id: UUID, client: ClientInfo, limiter: RateLimiter, scope: str = "mfa") -> None:
    enforce(await limiter.reserve_signin(scope, str(user_id), client.ip))


async def verify_second_factor(body: MfaVerifyRequest, client: ClientInfo, limiter: RateLimiter) -> Session:
    if (body.code is None) == (body.recovery_code is None):
        raise Problem(422, "validation_error", "Send a code or a recovery code.")
    user_id = await _challenge(body.challenge_token)
    await _mfa_gate(user_id, client, limiter)
    ctx, status = await user_context(user_id, client)
    session: Session | None = None
    async with tenant_session(ctx) as s:
        state = (await s.execute(text("SELECT fn_auth_session_state(:u)"), {"u": user_id})).scalar_one()
        u = (
            await s.execute(
                text("SELECT mfa_enabled, totp_last_step FROM users WHERE id = :u"), {"u": user_id}
            )
        ).one()
        totp = (await own_secrets(s)).totp_secret_enc
        if status == "active" and state == "ok" and u.mfa_enabled and totp is not None:
            good = False
            if body.code is not None:
                assert ctx.tier is not None  # noqa: S101  # nosec B101
                scope, scope_id = scope_of(ctx.tier, ctx.group_id, ctx.company_id)
                secret = (await cipher_for(s, scope, scope_id)).decrypt("totp", totp)
                step = verify_totp(secret, body.code, last_used_step=u.totp_last_step)
                good = step is not None and await _claim_step(s, user_id, step)
            else:
                good = await _use_recovery_code(s, cast(str, body.recovery_code))
            if good:
                session = await _open_session(s, ctx)
        if session is None:
            await write_audit(s, ctx, action="auth.mfa_failed", entity_type="users", entity_id=user_id)
    if session is None:
        await limiter.signin_failed("mfa", str(user_id), client.ip)
        raise Problem(401, "invalid_code", "That code is not correct.")
    await limiter.signin_succeeded("mfa", str(user_id), client.ip)
    return session


async def _use_recovery_code(s: AsyncSession, code: str) -> bool:
    """Single use: the database marks the person's own unused code in the same statement that finds it."""
    done = await s.execute(text("SELECT fn_auth_use_recovery_code(:h)"), {"h": hash_recovery_code(code)})
    return bool(done.scalar_one())


async def mfa_setup_start(token: str, client: ClientInfo, limiter: RateLimiter) -> tuple[str, str]:
    user_id = await _challenge(token)
    await _mfa_gate(user_id, client, limiter, "mfa_start")  # its own counter: starting is not a guess
    await limiter.signin_succeeded("mfa_start", str(user_id), client.ip)
    ctx, status = await user_context(user_id, client)
    assert ctx.tier is not None  # noqa: S101  # nosec B101
    async with tenant_session(ctx) as s:
        u = (await s.execute(text("SELECT mfa_enabled FROM users WHERE id = :u"), {"u": user_id})).one()
        if status != "active" or u.mfa_enabled:
            raise Problem(409, "mfa_already_set_up", "Two-step sign-in is already set up.")
        email, _ = await _personal(s, ctx)
        scope, scope_id = scope_of(ctx.tier, ctx.group_id, ctx.company_id)
        secret = new_totp_secret()
        enc = (await cipher_for(s, scope, scope_id)).encrypt("totp", secret)
        await s.execute(
            text("UPDATE users SET totp_secret_enc = :e, totp_last_step = NULL WHERE id = :u"),
            {"e": enc, "u": user_id},
        )
        await write_audit(s, ctx, action="auth.mfa_setup_started", entity_type="users", entity_id=user_id)
    return secret, provisioning_uri(secret, email)


async def mfa_setup_confirm(
    token: str, code: str, client: ClientInfo, limiter: RateLimiter
) -> tuple[Session, list[str]]:
    user_id = await _challenge(token)
    await _mfa_gate(user_id, client, limiter)
    ctx, status = await user_context(user_id, client)
    assert ctx.tier is not None  # noqa: S101  # nosec B101
    result: tuple[Session, list[str]] | None = None
    async with tenant_session(ctx) as s:
        u = (await s.execute(text("SELECT mfa_enabled FROM users WHERE id = :u"), {"u": user_id})).one()
        totp = (await own_secrets(s)).totp_secret_enc
        if status == "active" and not u.mfa_enabled and totp is not None:
            scope, scope_id = scope_of(ctx.tier, ctx.group_id, ctx.company_id)
            secret = (await cipher_for(s, scope, scope_id)).decrypt("totp", totp)
            step = verify_totp(secret, code)
            if step is not None:
                await s.execute(
                    text("UPDATE users SET mfa_enabled = true, totp_last_step = :s WHERE id = :u"),
                    {"s": step, "u": user_id},
                )
                codes = generate_recovery_codes()
                await s.execute(
                    text(
                        "UPDATE recovery_codes SET deleted_at = now()"
                        " WHERE user_id = :u AND deleted_at IS NULL"
                    ),
                    {"u": user_id},
                )
                for c in codes:
                    await s.execute(
                        text("INSERT INTO recovery_codes (user_id, code_hash) VALUES (:u, :h)"),
                        {"u": user_id, "h": hash_recovery_code(c)},
                    )
                await write_audit(s, ctx, action="auth.mfa_enrolled", entity_type="users", entity_id=user_id)
                result = (await _open_session(s, ctx), codes)
        if result is None:
            await write_audit(s, ctx, action="auth.mfa_failed", entity_type="users", entity_id=user_id)
    if result is None:
        await limiter.signin_failed("mfa", str(user_id), client.ip)
        raise Problem(401, "invalid_code", "That code is not correct.")
    await limiter.signin_succeeded("mfa", str(user_id), client.ip)
    return result


# ---- refresh and sign-out --------------------------------------------------------------------------


async def _revoke_family(s: AsyncSession, family: UUID) -> int:
    """Returns how many tokens were still live."""
    done = await s.execute(
        text("UPDATE refresh_tokens SET revoked_at = now() WHERE family_id = :f AND revoked_at IS NULL"),
        {"f": family},
    )
    return int(done.rowcount)  # type: ignore[attr-defined]


async def refresh(cookie: str | None, client: ClientInfo, mailer: MailSender) -> Session:
    check_origin(client)
    if not cookie:
        raise session_ended()
    async with tenant_session(_ANON) as s:
        t = (
            await s.execute(text("SELECT * FROM fn_auth_refresh_token(:h)"), {"h": hash_token(cookie)})
        ).one_or_none()
    if t is None:
        raise session_ended()
    ctx = _ctx(t.user_id, cast(Tier, t.tier), t.group_id, t.company_id, client)
    outcome, notify = "ok", None
    session: Session | None = None
    async with tenant_session(ctx) as s:
        if t.used_at is not None or t.revoked_at is not None:
            outcome = "reuse"
        elif t.expires_at <= now():
            outcome = "expired"
        elif (
            state := (
                await s.execute(text("SELECT fn_auth_session_state(:u)"), {"u": t.user_id})
            ).scalar_one()
        ) != "ok":
            outcome = state
        else:
            claimed = await s.execute(
                text(
                    "UPDATE refresh_tokens SET used_at = now()"
                    " WHERE id = :i AND used_at IS NULL AND revoked_at IS NULL"
                ),
                {"i": t.token_id},
            )
            if claimed.rowcount != 1:  # type: ignore[attr-defined]
                outcome = "reuse"
            else:
                refresh_value = new_refresh_token()
                await s.execute(
                    text(
                        "INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at)"
                        " VALUES (:u, :f, :h, :e)"
                    ),
                    {"u": t.user_id, "f": t.family_id, "h": hash_token(refresh_value), "e": refresh_expiry()},
                )
                session = Session(issue_token(user_id=t.user_id, session_id=t.family_id), refresh_value)
        if session is None:
            live = await _revoke_family(s, t.family_id)
            action = "auth.refresh_reuse" if outcome == "reuse" and live else "auth.session_ended"
            await write_audit(
                s, ctx, action=action, entity_type="users", entity_id=t.user_id, after={"reason": outcome}
            )
            if outcome == "reuse" and live:
                await s.execute(
                    text("INSERT INTO notifications (user_id, type, title, body) VALUES (:u, :t, :ti, :b)"),
                    {
                        "u": t.user_id,
                        "t": "security",
                        "ti": "Sign-in token reuse detected",
                        "b": "A used sign-in token was presented again, so all your sessions were ended.",
                    },
                )
                email, _ = await _personal(s, ctx)
                notify = email
    if notify:
        await mailer.send(
            MailMessage(
                notify,
                "Insure-IT: your sessions were ended",
                "A previously used sign-in token was presented again, so every session of yours was ended.\n"
                "If this was not you, change your password after signing in.",
                "refresh_reuse",
            )
        )
    if session is None:
        raise session_ended()
    return session


async def sign_out(cookie: str | None, client: ClientInfo) -> None:
    check_origin(client)
    if not cookie:
        return
    async with tenant_session(_ANON) as s:
        t = (
            await s.execute(text("SELECT * FROM fn_auth_refresh_token(:h)"), {"h": hash_token(cookie)})
        ).one_or_none()
    if t is None:
        return
    ctx = _ctx(t.user_id, cast(Tier, t.tier), t.group_id, t.company_id, client)
    async with tenant_session(ctx) as s:
        await _revoke_family(s, t.family_id)
        await write_audit(s, ctx, action="auth.signout", entity_type="users", entity_id=t.user_id)


# ---- forgot and reset, invites ---------------------------------------------------------------------


async def _issue_link(s: AsyncSession, user_id: UUID, purpose: str, ttl: timedelta) -> str:
    token = new_refresh_token()
    await s.execute(
        text(
            "INSERT INTO invites (user_id, purpose, token_hash, expires_at) VALUES (:u, :p, :h, now() + :t)"
        ),
        {"u": user_id, "p": purpose, "h": hash_token(token), "t": ttl},
    )
    return token


async def forgot_password(
    tier: Tier, alias: str | None, email_in: str, client: ClientInfo, limiter: RateLimiter, mailer: MailSender
) -> None:
    """Always the same answer. Counts every call, so the counter says nothing about the account."""
    a = "" if tier == "platform" else (alias or "").strip().upper()
    email = email_in.strip().lower()
    enforce(await limiter.reserve_forgot(client.ip))  # never touches sign-in counters
    async with tenant_session(_ANON) as s:
        found = (
            await s.execute(
                text("SELECT * FROM fn_auth_lookup(:t, :a, :h)"), {"t": tier, "a": a, "h": email_hmac(email)}
            )
        ).one_or_none()
    if found is None or found.status != "active":
        return
    if not await limiter.forgot_mail_allowed(a or "platform", email):
        return  # same reply, no mail: spamming an address cannot block its owner from asking later
    ctx = _ctx(found.user_id, tier, found.group_id, found.company_id, client)
    async with tenant_session(ctx) as s:
        token = await _issue_link(s, found.user_id, "password_reset", timedelta(minutes=RESET_MINUTES))
        await write_audit(
            s, ctx, action="auth.password_reset_requested", entity_type="users", entity_id=found.user_id
        )
    await mailer.send(
        MailMessage(
            email,
            "Reset your Insure-IT password",
            f"Open this link within {RESET_MINUTES} minutes to choose a new password:\n"
            f"{get_settings().app_origin}/reset-password#t={token}\n"
            "Two-step sign-in is not changed. If you did not ask, ignore this email.",
            "password_reset",
        )
    )


@dataclass(frozen=True, slots=True)
class Link:
    invite_id: UUID
    user_id: UUID


async def _valid_link(token: str, purpose: str) -> Link:
    async with tenant_session(_ANON) as s:
        row = (
            await s.execute(text("SELECT * FROM fn_auth_invite(:h)"), {"h": hash_token(token)})
        ).one_or_none()
    gone = Problem(410, "link_invalid", "This link has expired or was already used.")
    if row is None or row.purpose != purpose or row.used_at is not None or row.expires_at <= now():
        raise gone
    return Link(row.invite_id, row.user_id)


async def invite_info(token: str, client: ClientInfo) -> tuple[str, str]:
    link = await _valid_link(token, "invite")
    ctx, _ = await user_context(link.user_id, client)
    async with tenant_session(ctx) as s:
        email, _ = await _personal(s, ctx)
        if ctx.company_id is not None:
            sql = "SELECT name FROM companies WHERE id = :i"
            scope_id: UUID | None = ctx.company_id
        elif ctx.group_id is not None:
            sql, scope_id = "SELECT name FROM groups WHERE id = :i", ctx.group_id
        else:
            return email, "Insure-IT"
        name = (await s.execute(text(sql), {"i": scope_id})).scalar_one_or_none()
    return email, name or "Insure-IT"


async def accept_invite(token: str, password: str, client: ClientInfo) -> str:
    link = await _valid_link(token, "invite")
    ctx, _ = await user_context(link.user_id, client)
    async with tenant_session(ctx) as s:
        email, name = await _personal(s, ctx)
        check_password_rules(password, [email, name])
        used = await s.execute(
            text("UPDATE invites SET used_at = now() WHERE id = :i AND used_at IS NULL"),
            {"i": link.invite_id},
        )
        if used.rowcount != 1:  # type: ignore[attr-defined]
            raise Problem(410, "link_invalid", "This link has expired or was already used.")
        await s.execute(
            text(
                "UPDATE users SET password_hash = :p, password_changed_at = now(), status = 'active'"
                " WHERE id = :u AND status IN ('invited', 'active')"
            ),
            {"p": hash_password(password), "u": link.user_id},
        )
        await s.execute(  # sessions from before the invite never come back
            text("UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = :u AND revoked_at IS NULL"),
            {"u": link.user_id},
        )
        await write_audit(s, ctx, action="auth.invite_accepted", entity_type="users", entity_id=link.user_id)
    return issue_token(user_id=link.user_id, session_id=uuid4(), typ="mfa_pending")


async def reset_password(token: str, password: str, client: ClientInfo, limiter: RateLimiter) -> None:
    """`token` is a reset link token, or the password_change challenge from a 90-day rotation."""
    enforce(await limiter.reserve_reset(client.ip))
    link: Link | None = None
    if token.startswith("eyJ"):
        try:
            user_id = verify_token(token, "password_change").user_id
        except TokenError as exc:
            raise Problem(410, "link_invalid", "This link has expired or was already used.") from exc
    else:
        link = await _valid_link(token, "password_reset")
        user_id = link.user_id
    ctx, status = await user_context(user_id, client)
    if status != "active":
        raise Problem(410, "link_invalid", "This link has expired or was already used.")
    async with tenant_session(ctx) as s:
        email, name = await _personal(s, ctx)
        current = (await own_secrets(s)).password_hash
        check_password_rules(password, [email, name])
        if current and verify_password(current, password):
            raise Problem(422, "same_password", "Choose a password you have not used on this account.")
        if link is not None:
            used = await s.execute(
                text("UPDATE invites SET used_at = now() WHERE id = :i AND used_at IS NULL"),
                {"i": link.invite_id},
            )
            if used.rowcount != 1:  # type: ignore[attr-defined]
                raise Problem(410, "link_invalid", "This link has expired or was already used.")
        await s.execute(
            text("UPDATE users SET password_hash = :p, password_changed_at = now() WHERE id = :u"),
            {"p": hash_password(password), "u": user_id},
        )
        await s.execute(
            text("UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = :u AND revoked_at IS NULL"),
            {"u": user_id},
        )
        await write_audit(s, ctx, action="auth.password_changed", entity_type="users", entity_id=user_id)
