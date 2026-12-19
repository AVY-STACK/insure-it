"""First Platform Admin. Run once by an operator (scripts/seed.py) when a new environment has no users.

The person is created without consent: nobody is entitled to consent for them, so they record it on
first sign-in through POST /me/privacy/consent once a notice is published (C-01). The invite link goes
by e-mail only; it is never printed or logged."""

from datetime import timedelta
from uuid import UUID, uuid4

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import text

from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.context import TenantContext
from app.core.crypto import email_hmac
from app.core.db import tenant_session
from app.core.errors import Problem
from app.core.keys import PLATFORM_SCOPE_ID, cipher_for
from app.core.mail import MailMessage, MailSender
from app.core.tokens import hash_token, new_refresh_token

INVITE_HOURS = 72


async def create_platform_admin(name: str, email: str, mailer: MailSender) -> UUID:
    email = email.strip().lower()
    try:
        TypeAdapter(EmailStr).validate_python(email)
    except ValidationError as exc:
        raise Problem(422, "invalid_data", "That is not a valid e-mail address.") from exc
    token = new_refresh_token()
    user_id = uuid4()
    ctx = TenantContext(user_id=None, tier="platform", is_admin=True)
    async with tenant_session(ctx) as session:
        if (
            await session.execute(
                text("SELECT 1 FROM users WHERE tier = 'platform' AND deleted_at IS NULL LIMIT 1")
            )
        ).first():
            raise Problem(
                409, "already_seeded", "A Platform user already exists. Invite further admins in the app."
            )
        cipher = await cipher_for(session, "platform", PLATFORM_SCOPE_ID)
        await session.execute(
            text(
                "INSERT INTO users (id, tier, is_admin, name_enc, email_enc, email_hmac, status)"
                " VALUES (:i, 'platform', true, :n, :e, :h, 'invited')"
            ),
            {
                "i": user_id,
                "n": cipher.encrypt("name", name),
                "e": cipher.encrypt("email", email),
                "h": email_hmac(email),
            },
        )
        await session.execute(
            text(
                "INSERT INTO invites (user_id, purpose, token_hash, expires_at) VALUES (:u, 'invite', "
                ":h, now() + :t)"
            ),
            {"u": user_id, "h": hash_token(token), "t": timedelta(hours=INVITE_HOURS)},
        )
        await write_audit(
            session, ctx, action="users.create", entity_type="users", entity_id=user_id,
            after={"tier": "platform", "is_admin": True, "status": "invited", "email": email},
        )  # fmt: skip
    link = f"{get_settings().app_origin}/accept-invite#t={token}"
    await mailer.send(
        MailMessage(
            email,
            "You are invited to Insure-IT",
            f"You have been invited as Platform Admin. Open this link within {INVITE_HOURS} hours to set "
            f"your password:\n{link}",
            "invite",
        )
    )
    return user_id
