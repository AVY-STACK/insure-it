"""People of every tier and the roles of a company.

Rules kept here: allowed e-mail domains (and never a generic provider), one person per e-mail in a scope,
consent on every save of personal data, name/e-mail/phone locked after first sign-in (an admin may correct
them; changing the e-mail then needs the admin's fresh authenticator code, ends the person's sign-in and
sends them through an invite again), soft delete with restore by the tier above the one that deleted.
"""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.config import get_settings
from app.core.context import Tier
from app.core.crypto import FieldCipher, email_hmac
from app.core.errors import Problem
from app.core.jsontypes import JsonValue
from app.core.keys import cipher_for, scope_of
from app.core.mail import MailMessage
from app.core.mfa import verify_totp
from app.core.pagination import Cursor, decode_cursor, make_page
from app.core.session import RequestContext
from app.core.tokens import hash_token, new_refresh_token
from app.modules.common import ConsentIn, forbidden, not_found
from app.modules.privacy import service as privacy
from app.modules.users.schemas import (
    PermissionList,
    PermissionOut,
    RoleIn,
    RoleList,
    RoleOut,
    RoleRef,
    RoleUpdate,
    UserCreate,
    UserOut,
    UserPage,
    UserUpdate,
)

INVITE_HOURS = 72


def jl(items: Iterable[str]) -> JsonValue:
    out: list[JsonValue] = []
    out.extend(items)
    return out


GENERIC_DOMAINS = frozenset(
    {
        "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "ymail.com", "outlook.com",
        "hotmail.com", "live.com", "msn.com", "rediffmail.com", "rediff.com", "icloud.com", "me.com",
        "aol.com", "proton.me", "protonmail.com", "zoho.com", "zohomail.in", "mail.com", "gmx.com",
    }
)  # fmt: skip
STARTING_ROLES: tuple[tuple[str, bool, tuple[str, ...]], ...] = (
    (
        "Insurance coordinator", False,
        ("policies.view", "policies.edit", "documents.upload", "incidents.report", "incidents.review",
         "claims.work", "claims.email", "reports.view"),
    ),
    ("Plant reporter", True, ("policies.view", "incidents.report")),
    (
        "Finance", False,
        ("policies.view", "premiums.record", "documents.upload", "claims.confirm_settlement", "data.upload",
         "reports.view"),
    ),
    ("Management", False, ("policies.view", "incidents.review", "claims.approve_submission", "reports.view")),
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Scope:
    tier: Tier
    group_id: UUID | None
    company_id: UUID | None

    @property
    def where(self) -> str:
        if self.tier == "company":
            return "u.tier = 'company' AND u.company_id = :c"
        if self.tier == "group":
            return "u.tier = 'group' AND u.group_id = :g"
        return "u.tier = 'platform'"

    @property
    def args(self) -> dict[str, UUID | None]:
        return {"c": self.company_id, "g": self.group_id}


async def company_scope(rc: RequestContext) -> Scope:
    """The chosen company with its real group (a platform user has no group of their own)."""
    company = rc.require_company()
    group = (
        await rc.session.execute(text("SELECT group_id FROM companies WHERE id = :c"), {"c": company})
    ).scalar_one_or_none()
    if group is None:
        raise not_found()
    return Scope("company", group, company)


def group_scope(rc: RequestContext) -> Scope:
    return Scope("group", rc.principal.group_id, None)


def platform_scope() -> Scope:
    return Scope("platform", None, None)


async def cipher(rc: RequestContext, scope: Scope) -> FieldCipher:
    key_scope, key_id = scope_of(scope.tier, scope.group_id, scope.company_id)
    return await cipher_for(rc.session, key_scope, key_id)


# ---- reading -----------------------------------------------------------------------------------------


async def _attach(
    rc: RequestContext, rows: list[object]
) -> tuple[dict[UUID, list[RoleRef]], dict[UUID, list[UUID]]]:
    ids = [r.id for r in rows]  # type: ignore[attr-defined]
    roles: dict[UUID, list[RoleRef]] = {i: [] for i in ids}
    plants: dict[UUID, list[UUID]] = {i: [] for i in ids}
    if not ids:
        return roles, plants
    for r in (
        await rc.session.execute(
            text(
                "SELECT ur.user_id, r.id, r.name FROM user_roles ur JOIN roles r ON r.id = ur.role_id"
                " WHERE ur.user_id = ANY(:ids) AND ur.deleted_at IS NULL AND r.deleted_at IS NULL ORDER "
                "BY r.name"
            ),
            {"ids": ids},
        )
    ).all():
        roles[r.user_id].append(RoleRef(id=r.id, name=r.name))
    for r in (
        await rc.session.execute(
            text(
                "SELECT user_id, plant_id FROM user_plants WHERE user_id = ANY(:ids) AND deleted_at IS NULL"
            ),
            {"ids": ids},
        )
    ).all():
        plants[r.user_id].append(r.plant_id)
    return roles, plants


def _view(
    r: object, c: FieldCipher, roles: dict[UUID, list[RoleRef]], plants: dict[UUID, list[UUID]]
) -> UserOut:
    return UserOut(
        id=r.id, tier=r.tier, name=c.decrypt("name", bytes(r.name_enc)),  # type: ignore[attr-defined]
        email=c.decrypt("email", bytes(r.email_enc)) if r.email_enc else None,  # type: ignore[attr-defined]
        phone=c.decrypt("phone", bytes(r.phone_enc)) if r.phone_enc else None,  # type: ignore[attr-defined]
        is_admin=r.is_admin, status=r.status, first_signin_at=r.first_signin_at,  # type: ignore[attr-defined]
        created_at=r.created_at, deleted_at=r.deleted_at,  # type: ignore[attr-defined]
        roles=roles[r.id], plant_ids=plants[r.id],  # type: ignore[attr-defined]
    )  # fmt: skip


_COLUMNS = (
    "u.id, u.tier, u.name_enc, u.email_enc, u.phone_enc, u.is_admin, u.status, u.first_signin_at,"
    " u.created_at, u.deleted_at, u.group_id, u.company_id, u.deleted_by"
)


async def list_users(
    rc: RequestContext, scope: Scope, limit: int, raw_cursor: str | None,
    status: str | None, email: str | None, deleted: bool,
) -> UserPage:  # fmt: skip
    cursor: Cursor | None = decode_cursor(raw_cursor)
    rows = (
        await rc.session.execute(
            text(
                f"SELECT {_COLUMNS} FROM users u WHERE {scope.where}"  # noqa: S608  # nosec B608
                f" AND (u.deleted_at IS NOT NULL) = :del AND (CAST(:st AS text) IS NULL OR u.status = :st)"
                " AND (CAST(:eh AS bytea) IS NULL OR u.email_hmac = :eh)"
                " AND (CAST(:ts AS timestamptz) IS NULL OR u.created_at < :ts"
                " OR (u.created_at = :ts AND u.id > :id))"
                " ORDER BY u.created_at DESC, u.id ASC LIMIT :n"
            ),
            {
                **scope.args, "del": deleted, "st": status, "eh": email_hmac(email) if email else None,
                "ts": cursor.created_at if cursor else None, "id": cursor.id if cursor else UUID(int=0),
                "n": limit + 1,
            },
        )
    ).all()  # fmt: skip
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    roles, plants = await _attach(rc, list(page.items))
    if not page.items:  # nothing to decrypt; a read-only session may not create a missing key
        return UserPage(items=[], next_cursor=None)
    c = await cipher(rc, scope)
    return UserPage(items=[_view(r, c, roles, plants) for r in page.items], next_cursor=page.next_cursor)


async def _row(rc: RequestContext, scope: Scope, user_id: UUID, *, deleted: bool = False) -> object:
    row = (
        await rc.session.execute(
            text(
                f"SELECT {_COLUMNS} FROM users u"  # noqa: S608  # nosec B608
                f" WHERE u.id = :i AND {scope.where} AND (u.deleted_at IS NOT NULL) = :del"
            ),
            {**scope.args, "i": user_id, "del": deleted},
        )
    ).first()
    if row is None:
        raise not_found()
    return row


async def get_user(rc: RequestContext, scope: Scope, user_id: UUID) -> UserOut:
    row = await _row(rc, scope, user_id)
    roles, plants = await _attach(rc, [row])
    return _view(row, await cipher(rc, scope), roles, plants)


# ---- creating and changing ---------------------------------------------------------------------------


async def check_email(rc: RequestContext, scope: Scope, email: str) -> None:
    domain = email.rsplit("@", 1)[1].lower()
    if domain in GENERIC_DOMAINS:
        raise Problem(422, "generic_domain", "Personal e-mail providers cannot be used for staff.")
    if scope.tier != "company":
        return
    allowed = {
        r.domain
        for r in (
            await rc.session.execute(
                text("SELECT domain FROM allowed_email_domains WHERE company_id = :c AND deleted_at IS NULL"),
                {"c": scope.company_id},
            )
        ).all()
    }
    if not allowed:
        raise Problem(422, "no_allowed_domains", "Add an allowed e-mail domain for this company first.")
    if domain not in allowed:
        raise Problem(422, "domain_not_allowed", "This e-mail domain is not allowed for this company.")


async def _taken(rc: RequestContext, scope: Scope, email: str, *, except_id: UUID | None = None) -> bool:
    row = await rc.session.execute(
        text(
            f"SELECT 1 FROM users u WHERE {scope.where} AND u.email_hmac = :h AND u.deleted_at IS NULL"  # noqa: S608  # nosec B608
            " AND (CAST(:x AS uuid) IS NULL OR u.id <> :x)"
        ),
        {**scope.args, "h": email_hmac(email), "x": except_id},
    )
    return row.first() is not None


async def _ids_in_scope(rc: RequestContext, table: str, ids: list[UUID], company: UUID | None) -> None:
    if not ids:
        return
    found = (
        await rc.session.execute(
            text(
                f"SELECT count(*) FROM {table} WHERE id = ANY(:ids) AND company_id = :c AND deleted_at IS "  # noqa: S608  # nosec B608
                f"NULL"
            ),
            {"ids": list(set(ids)), "c": company},
        )
    ).scalar_one()
    if found != len(set(ids)):
        raise Problem(422, "invalid_reference", "A role or plant does not exist in this company.")


async def issue_invite(rc: RequestContext, user_id: UUID, email: str, scope_name: str) -> None:
    token = new_refresh_token()
    await rc.session.execute(
        text(
            "UPDATE invites SET deleted_at = now() WHERE user_id = :u AND purpose = 'invite' AND used_at "
            "IS NULL AND deleted_at IS NULL"
        ),
        {"u": user_id},
    )
    await rc.session.execute(
        text(
            "INSERT INTO invites (user_id, purpose, token_hash, expires_at) VALUES (:u, 'invite', :h, "
            "now() + :t)"
        ),
        {"u": user_id, "h": hash_token(token), "t": timedelta(hours=INVITE_HOURS)},
    )
    mailer = rc.sender()
    link = f"{get_settings().app_origin}/accept-invite#t={token}"
    message = MailMessage(
        email,
        "You are invited to Insure-IT",
        f"You have been invited to {scope_name}. Open this link within {INVITE_HOURS} hours to set your "
        f"password:\n{link}",
        "invite",
    )

    async def send() -> None:
        await mailer.send(message)

    rc.after_commit.append(send)


async def create_user(rc: RequestContext, scope: Scope, body: UserCreate, scope_name: str) -> UserOut:
    consent: ConsentIn = await privacy.require_consent(rc, body.consent)
    email = str(body.email).strip().lower()
    await check_email(rc, scope, email)
    if await _taken(rc, scope, email):
        raise Problem(409, "email_taken", "A person with this e-mail already exists here.")
    await _ids_in_scope(rc, "roles", body.role_ids, scope.company_id)
    await _ids_in_scope(rc, "plants", body.plant_ids, scope.company_id)
    c = await cipher(rc, scope)
    user_id = uuid4()
    is_admin = True if scope.tier != "company" else body.is_admin
    await rc.session.execute(
        text(
            "INSERT INTO users (id, tier, group_id, company_id, is_admin, name_enc, email_enc, "
            "email_hmac, phone_enc,"
            " status) VALUES (:i, :t, :g, :c, :a, :n, :e, :h, :p, 'invited')"
        ),
        {
            "i": user_id, "t": scope.tier, "g": scope.group_id, "c": scope.company_id, "a": is_admin,
            "n": c.encrypt("name", body.name), "e": c.encrypt("email", email), "h": email_hmac(email),
            "p": c.encrypt("phone", body.phone) if body.phone else None,
        },
    )  # fmt: skip
    for role_id in set(body.role_ids):
        await rc.session.execute(
            text("INSERT INTO user_roles (group_id, company_id, user_id, role_id) VALUES (:g, :c, :u, :r)"),
            {"g": scope.group_id, "c": scope.company_id, "u": user_id, "r": role_id},
        )
    for plant_id in set(body.plant_ids):
        await rc.session.execute(
            text("INSERT INTO user_plants (group_id, company_id, user_id, plant_id) VALUES (:g, :c, :u, :p)"),
            {"g": scope.group_id, "c": scope.company_id, "u": user_id, "p": plant_id},
        )
    await privacy.record_consent(
        rc, consent, person_id=user_id, tier=scope.tier, group_id=scope.group_id, company_id=scope.company_id
    )
    await issue_invite(rc, user_id, email, scope_name)
    await rc.audit(
        "users.create",
        "users",
        user_id,
        after={"tier": scope.tier, "is_admin": is_admin, "status": "invited", "email": email},
        company_id=scope.company_id,
        group_id=scope.group_id,
    )
    if scope.tier == "platform":
        await privacy.complete_deferred_withdrawals(rc)
    return await get_user(rc, scope, user_id)


async def update_user(rc: RequestContext, scope: Scope, user_id: UUID, body: UserUpdate) -> UserOut:
    row = await _row(rc, scope, user_id)
    c = await cipher(rc, scope)
    personal = {"name": body.name, "email": body.email, "phone": body.phone}
    changing = {k: v for k, v in personal.items() if v is not None}
    if row.status == "anonymised":  # type: ignore[attr-defined]
        raise Problem(409, "anonymised", "This person has been anonymised.")
    signed_in_before = row.first_signin_at is not None  # type: ignore[attr-defined]
    if changing and signed_in_before and user_id == rc.principal.user_id:
        raise Problem(403, "locked_after_signin", "Your name, e-mail and phone are locked. Ask an admin.")
    if changing:
        consent = await privacy.require_consent(rc, body.consent)
    new_email = str(body.email).strip().lower() if body.email else None
    email_changed = new_email is not None and new_email != c.decrypt("email", bytes(row.email_enc))  # type: ignore[attr-defined]
    if email_changed and new_email:
        await check_email(rc, scope, new_email)
        if await _taken(rc, scope, new_email, except_id=user_id):
            raise Problem(409, "email_taken", "A person with this e-mail already exists here.")
        if signed_in_before:
            await _fresh_totp(rc, body.totp_code)
    before = await get_user(rc, scope, user_id)
    sets: list[str] = []
    args: dict[str, object] = {"i": user_id}
    if body.name:
        sets.append("name_enc = :n")
        args["n"] = c.encrypt("name", body.name)
    if body.phone:
        sets.append("phone_enc = :p")
        args["p"] = c.encrypt("phone", body.phone)
    if email_changed and new_email:
        sets += ["email_enc = :e", "email_hmac = :h"]
        args |= {"e": c.encrypt("email", new_email), "h": email_hmac(new_email)}
        if signed_in_before:  # sign-in ends, MFA and password start again through an invite
            sets += [
                "password_hash = NULL",
                "totp_secret_enc = NULL",
                "mfa_enabled = false",
                "status = 'invited'",
                "totp_last_step = NULL",
            ]
    if body.is_admin is not None and scope.tier == "company":
        sets.append("is_admin = :a")
        args["a"] = body.is_admin
    if sets:
        await rc.session.execute(text(f"UPDATE users SET {', '.join(sets)} WHERE id = :i"), args)  # noqa: S608  # nosec B608
    if changing:
        await privacy.record_consent(
            rc,
            consent,
            person_id=user_id,
            tier=scope.tier,
            group_id=scope.group_id,
            company_id=scope.company_id,
        )
    if email_changed and new_email and signed_in_before:
        old_email = before.email or ""
        notice = (
            "An administrator changed the e-mail address of your Insure-IT account. Your sessions were ended."
            " If this was not expected, contact your administrator."
        )
        rc.after_commit.append(
            _notify(rc, old_email, "Your Insure-IT e-mail address was changed", "kind_email_changed", notice)
        )
        await issue_invite(rc, user_id, new_email, "Insure-IT")
    after = await get_user(rc, scope, user_id)
    await rc.audit(
        "users.update", "users", user_id,
        before=before.model_dump(mode="json", include={"name", "email", "phone", "is_admin", "status"}),
        after=after.model_dump(mode="json", include={"name", "email", "phone", "is_admin", "status"}),
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return after


def _notify(rc: RequestContext, to: str, subject: str, kind: str, body: str) -> Callable[[], Awaitable[None]]:
    mailer = rc.sender()

    async def send() -> None:
        if to:
            await mailer.send(MailMessage(to, subject, body, kind))

    return send


async def _fresh_totp(rc: RequestContext, code: str | None) -> None:
    """Security-sensitive change: the acting admin proves possession of their authenticator now."""
    if code is None:
        raise Problem(403, "fresh_totp_required", "Enter a current authenticator code to make this change.")
    me = (
        await rc.session.execute(
            text(
                "SELECT s.totp_secret_enc, u.totp_last_step, u.tier, u.group_id, u.company_id"
                " FROM users u, fn_auth_own_secrets() s WHERE u.id = :u"
            ),
            {"u": rc.principal.user_id},
        )
    ).one()
    key_scope, key_id = scope_of(me.tier, me.group_id, me.company_id)
    secret = (await cipher_for(rc.session, key_scope, key_id)).decrypt("totp", bytes(me.totp_secret_enc))
    step = verify_totp(secret, code, last_used_step=me.totp_last_step)
    claimed = False
    if step is not None:
        done = await rc.session.execute(
            text(
                "UPDATE users SET totp_last_step = :s WHERE id = :u AND (totp_last_step IS NULL OR "
                "totp_last_step < :s)"
            ),
            {"s": step, "u": rc.principal.user_id},
        )
        claimed = done.rowcount == 1  # type: ignore[attr-defined]
    if not claimed:
        raise Problem(403, "fresh_totp_required", "Enter a current authenticator code to make this change.")


async def set_status(rc: RequestContext, scope: Scope, user_id: UUID, to: str) -> UserOut:
    row = await _row(rc, scope, user_id)
    allowed = {"inactive": ("active",), "active": ("inactive",)}[to]
    if row.status not in allowed:  # type: ignore[attr-defined]
        raise Problem(409, "invalid_state", f"A {row.status} person cannot be set to {to}.")  # type: ignore[attr-defined]
    await rc.session.execute(text("UPDATE users SET status = :s WHERE id = :i"), {"s": to, "i": user_id})
    await rc.audit(
        "users.deactivate" if to == "inactive" else "users.reactivate",
        "users",
        user_id,
        before={"status": row.status},  # type: ignore[attr-defined]
        after={"status": to},
        company_id=scope.company_id,
        group_id=scope.group_id,
    )
    return await get_user(rc, scope, user_id)


async def delete_user(rc: RequestContext, scope: Scope, user_id: UUID) -> None:
    await _row(rc, scope, user_id)
    await rc.session.execute(text("UPDATE users SET deleted_at = now() WHERE id = :i"), {"i": user_id})
    await rc.audit("users.delete", "users", user_id, company_id=scope.company_id, group_id=scope.group_id)


async def rank_of(rc: RequestContext, user_id: UUID | None) -> int:
    """company user 0, company admin 1, group admin 2, platform admin 3 (who may restore whose deletion)."""
    if user_id is None:
        return 0
    row = (
        await rc.session.execute(text("SELECT tier, is_admin FROM users WHERE id = :u"), {"u": user_id})
    ).first()
    if row is None:
        return 0
    return {"company": 1 if row.is_admin else 0, "group": 2, "platform": 3}[row.tier]


async def restore_allowed(rc: RequestContext, deleted_by: UUID | None) -> bool:
    mine = {"company": 1 if rc.principal.is_admin else 0, "group": 2, "platform": 3}[rc.principal.tier]
    return mine > await rank_of(rc, deleted_by)


async def restore_user(rc: RequestContext, scope: Scope, user_id: UUID) -> UserOut:
    row = await _row(rc, scope, user_id, deleted=True)
    if not await restore_allowed(rc, row.deleted_by):  # type: ignore[attr-defined]
        raise forbidden("Only the tier above the one that deleted this can restore it.")
    await rc.session.execute(text("UPDATE users SET deleted_at = NULL WHERE id = :i"), {"i": user_id})
    await rc.audit("users.restore", "users", user_id, company_id=scope.company_id, group_id=scope.group_id)
    return await get_user(rc, scope, user_id)


async def resend_invite(rc: RequestContext, scope: Scope, user_id: UUID, scope_name: str) -> None:
    row = await _row(rc, scope, user_id)
    if row.status != "invited":  # type: ignore[attr-defined]
        raise Problem(409, "invalid_state", "Only a person who has not accepted yet can be invited again.")
    email = (await cipher(rc, scope)).decrypt("email", bytes(row.email_enc))  # type: ignore[attr-defined]
    await issue_invite(rc, user_id, email, scope_name)
    await rc.audit(
        "users.invite_resent", "users", user_id, company_id=scope.company_id, group_id=scope.group_id
    )


async def set_roles(rc: RequestContext, scope: Scope, user_id: UUID, role_ids: list[UUID]) -> UserOut:
    await _row(rc, scope, user_id)
    wanted = set(role_ids)
    await _ids_in_scope(rc, "roles", list(wanted), scope.company_id)
    before = await get_user(rc, scope, user_id)
    await rc.session.execute(
        text(
            "UPDATE user_roles SET deleted_at = now() WHERE user_id = :u AND deleted_at IS NULL AND NOT "
            "(role_id = ANY(:ids))"
        ),
        {"u": user_id, "ids": list(wanted)},
    )
    for r in wanted - {x.id for x in before.roles}:
        await rc.session.execute(
            text("INSERT INTO user_roles (group_id, company_id, user_id, role_id) VALUES (:g, :c, :u, :r)"),
            {"g": scope.group_id, "c": scope.company_id, "u": user_id, "r": r},
        )
    await rc.audit(
        "users.roles",
        "users",
        user_id,
        before={"roles": jl(str(x.id) for x in before.roles)},
        after={"roles": jl(sorted(str(x) for x in wanted))},
        company_id=scope.company_id,
        group_id=scope.group_id,
    )
    return await get_user(rc, scope, user_id)


async def set_plants(rc: RequestContext, scope: Scope, user_id: UUID, plant_ids: list[UUID]) -> UserOut:
    await _row(rc, scope, user_id)
    wanted = set(plant_ids)
    await _ids_in_scope(rc, "plants", list(wanted), scope.company_id)
    before = await get_user(rc, scope, user_id)
    await rc.session.execute(
        text(
            "UPDATE user_plants SET deleted_at = now() WHERE user_id = :u AND deleted_at IS NULL AND NOT "
            "(plant_id = ANY(:ids))"
        ),
        {"u": user_id, "ids": list(wanted)},
    )
    for p in wanted - set(before.plant_ids):
        await rc.session.execute(
            text("INSERT INTO user_plants (group_id, company_id, user_id, plant_id) VALUES (:g, :c, :u, :p)"),
            {"g": scope.group_id, "c": scope.company_id, "u": user_id, "p": p},
        )
    await rc.audit(
        "users.plants",
        "users",
        user_id,
        before={"plants": jl(sorted(str(x) for x in before.plant_ids))},
        after={"plants": jl(sorted(str(x) for x in wanted))},
        company_id=scope.company_id,
        group_id=scope.group_id,
    )
    return await get_user(rc, scope, user_id)


# ---- roles ------------------------------------------------------------------------------------------


async def _roles(rc: RequestContext, company: UUID, role_id: UUID | None = None) -> list[RoleOut]:
    rows = (
        await rc.session.execute(
            text(
                "SELECT r.id, r.name, r.plant_scoped, coalesce(array_agg(rp.permission_code ORDER BY "
                "rp.permission_code)"
                " FILTER (WHERE rp.permission_code IS NOT NULL), '{}') AS perms FROM roles r"
                " LEFT JOIN role_permissions rp ON rp.role_id = r.id AND rp.deleted_at IS NULL"
                " WHERE r.company_id = :c AND r.deleted_at IS NULL AND (CAST(:r AS uuid) IS NULL OR r.id "
                "= :r)"
                " GROUP BY r.id ORDER BY r.name LIMIT 200"
            ),
            {"c": company, "r": role_id},
        )
    ).all()
    return [
        RoleOut(id=r.id, name=r.name, plant_scoped=r.plant_scoped, permissions=list(r.perms)) for r in rows
    ]


async def list_roles(rc: RequestContext, company: UUID) -> RoleList:
    return RoleList(items=await _roles(rc, company))


async def get_role(rc: RequestContext, company: UUID, role_id: UUID) -> RoleOut:
    found = await _roles(rc, company, role_id)
    if not found:
        raise not_found()
    return found[0]


async def create_role_with(
    rc: RequestContext, scope: Scope, name: str, plant_scoped: bool, permissions: list[str]
) -> UUID:
    role_id = uuid4()
    await rc.session.execute(
        text("INSERT INTO roles (id, group_id, company_id, name, plant_scoped) VALUES (:i, :g, :c, :n, :p)"),
        {"i": role_id, "g": scope.group_id, "c": scope.company_id, "n": name, "p": plant_scoped},
    )
    for code in sorted(set(permissions)):
        await rc.session.execute(
            text(
                "INSERT INTO role_permissions (group_id, company_id, role_id, permission_code) VALUES "
                "(:g, :c, :r, :p)"
            ),
            {"g": scope.group_id, "c": scope.company_id, "r": role_id, "p": code},
        )
    return role_id


async def create_role(rc: RequestContext, scope: Scope, body: RoleIn) -> RoleOut:
    if await _role_name_taken(rc, scope, body.name):
        raise Problem(409, "role_exists", "A role with this name already exists.")
    role_id = await create_role_with(rc, scope, body.name, body.plant_scoped, list(body.permissions))
    await rc.audit(
        "roles.create",
        "roles",
        role_id,
        after=body.model_dump(mode="json"),
        company_id=scope.company_id,
        group_id=scope.group_id,
    )
    return await get_role(rc, scope.company_id or UUID(int=0), role_id)


async def _role_name_taken(
    rc: RequestContext, scope: Scope, name: str, except_id: UUID | None = None
) -> bool:
    row = await rc.session.execute(
        text(
            "SELECT 1 FROM roles WHERE company_id = :c AND lower(name) = lower(:n) AND deleted_at IS NULL"
            " AND (CAST(:x AS uuid) IS NULL OR id <> :x)"
        ),
        {"c": scope.company_id, "n": name, "x": except_id},
    )
    return row.first() is not None


async def update_role(rc: RequestContext, scope: Scope, role_id: UUID, body: RoleUpdate) -> RoleOut:
    company = scope.company_id or UUID(int=0)
    before = await get_role(rc, company, role_id)
    if body.name and await _role_name_taken(rc, scope, body.name, role_id):
        raise Problem(409, "role_exists", "A role with this name already exists.")
    if body.name or body.plant_scoped is not None:
        await rc.session.execute(
            text(
                "UPDATE roles SET name = coalesce(:n, name), plant_scoped = coalesce(:p, plant_scoped) "
                "WHERE id = :i"
            ),
            {"n": body.name, "p": body.plant_scoped, "i": role_id},
        )
    if body.permissions is not None:
        wanted = set(body.permissions)
        await rc.session.execute(
            text(
                "UPDATE role_permissions SET deleted_at = now() WHERE role_id = :r AND deleted_at IS "
                "NULL AND NOT (permission_code = ANY(:p))"
            ),
            {"r": role_id, "p": list(wanted)},
        )
        for code in sorted(wanted - set(before.permissions)):
            await rc.session.execute(
                text(
                    "INSERT INTO role_permissions (group_id, company_id, role_id, permission_code) "
                    "VALUES (:g, :c, :r, :p)"
                ),
                {"g": scope.group_id, "c": scope.company_id, "r": role_id, "p": code},
            )
    after = await get_role(rc, company, role_id)
    await rc.audit(
        "roles.update",
        "roles",
        role_id,
        before=before.model_dump(mode="json"),
        after=after.model_dump(mode="json"),
        company_id=scope.company_id,
        group_id=scope.group_id,
    )
    return after


async def delete_role(rc: RequestContext, scope: Scope, role_id: UUID) -> None:
    await get_role(rc, scope.company_id or UUID(int=0), role_id)
    used = (
        await rc.session.execute(
            text("SELECT 1 FROM user_roles WHERE role_id = :r AND deleted_at IS NULL LIMIT 1"), {"r": role_id}
        )
    ).first()
    if used:
        raise Problem(409, "role_in_use", "Remove this role from its people first.")
    await rc.session.execute(text("UPDATE roles SET deleted_at = now() WHERE id = :i"), {"i": role_id})
    await rc.audit("roles.delete", "roles", role_id, company_id=scope.company_id, group_id=scope.group_id)


async def permissions(rc: RequestContext) -> PermissionList:
    rows = (await rc.session.execute(text("SELECT code, description FROM permissions ORDER BY code"))).all()
    return PermissionList(items=[PermissionOut(code=r.code, description=r.description) for r in rows])


async def seed_starting_roles(rc: RequestContext, scope: Scope) -> None:
    for name, plant_scoped, perms in STARTING_ROLES:
        await create_role_with(rc, scope, name, plant_scoped, list(perms))


async def scope_label(rc: RequestContext, scope: Scope) -> str:
    if scope.tier == "platform":
        return "Insure-IT"
    table, ident = ("companies", scope.company_id) if scope.tier == "company" else ("groups", scope.group_id)
    name = (
        await rc.session.execute(text(f"SELECT name FROM {table} WHERE id = :i"), {"i": ident})  # noqa: S608  # nosec B608
    ).scalar_one_or_none()
    return str(name or "Insure-IT")
