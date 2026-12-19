"""Demo data for the LOCAL stack only: `python -m app.seed demo` (make seed-demo).

Creates sandbox group DEMO with companies DEMOA and DEMOB, a user for every role, plants, storage
locations, two insurers and sample policies, so the built screens show data. Everything is flagged
`is_demo`. It refuses to run outside the local and test environments, and it is safe to run twice: when
group DEMO exists it changes nothing.

Claims, incidents and uploads are added as those modules are built (spec section 13).

All demo users share one public demo password and one demo authenticator secret (printed at the end).
They exist only in a local database, never in AWS. The consent notice published here is test text."""

import argparse
import asyncio
import sys
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.context import TenantContext, apply_context
from app.core.crypto import email_hmac
from app.core.db import tenant_session
from app.core.keys import PLATFORM_SCOPE_ID, cipher_for
from app.core.passwords import hash_password
from app.modules.policies.rules import build_schedule
from app.modules.users.service import STARTING_ROLES

ALLOWED_ENVS = frozenset({"local", "test"})
DEMO_PASSWORD = "Demo-Password-2026-Local"  # noqa: S105  # nosec B105  # public, local only
DEMO_TOTP = "JBSWY3DPEHPK3PXPJBSWY3DPEE"  # public, local only; add it to any authenticator app
DOMAIN = "demo.example"
PURPOSE = "run_insurance_claims"
NOTICE_TEXT = "TEST TEXT FOR LOCAL DEMO ONLY. Not approved by AVY legal. Never publish this anywhere real."


Line = tuple[str, str | None, UUID | None, Decimal, UUID]  # basis, stock category, location, sum, plant


class Refused(Exception):
    """The seed will not run here."""


def _platform() -> TenantContext:
    return TenantContext(user_id=None, tier="platform", is_admin=True)


async def _user(
    session: AsyncSession,
    *,
    tier: str,
    name: str,
    local: str,
    group: UUID | None,
    company: UUID | None,
    is_admin: bool,
    notice_version: int,
    back: TenantContext,
    roles: tuple[UUID, ...] = (),
    plants: tuple[UUID, ...] = (),
) -> UUID:
    scope, scope_id = (
        ("company", company) if company else ("group", group) if group else ("platform", PLATFORM_SCOPE_ID)
    )
    assert scope_id is not None  # noqa: S101  # nosec B101
    cipher = await cipher_for(session, scope, scope_id)  # type: ignore[arg-type]
    email = f"{local}@{DOMAIN}"
    uid = uuid4()
    await session.execute(
        text(
            "INSERT INTO users (id, tier, group_id, company_id, is_admin, name_enc, email_enc, email_hmac,"
            " status) VALUES (:i, :t, :g, :c, :a, :n, :e, :h, 'invited')"
        ),
        {
            "i": uid, "t": tier, "g": group, "c": company, "a": is_admin,
            "n": cipher.encrypt("name", name), "e": cipher.encrypt("email", email), "h": email_hmac(email),
        },
    )  # fmt: skip
    # The database lets only the person set their own credentials, so the demo person does exactly that:
    # the same statement the accept-invite flow runs, under that person's own context. Local only.
    own = TenantContext(user_id=uid, tier=tier, group_id=group, company_id=company, is_admin=is_admin)  # type: ignore[arg-type]
    await apply_context(session, own)
    await session.execute(
        text(
            "UPDATE users SET password_hash = :p, totp_secret_enc = :o, mfa_enabled = true,"
            " status = 'active',"
            " password_changed_at = now(), first_signin_at = now() WHERE id = :i"
        ),
        {"p": hash_password(DEMO_PASSWORD), "o": cipher.encrypt("totp", DEMO_TOTP), "i": uid},
    )
    await apply_context(session, back)
    for role in roles:
        await session.execute(
            text("INSERT INTO user_roles (group_id, company_id, user_id, role_id) VALUES (:g, :c, :u, :r)"),
            {"g": group, "c": company, "u": uid, "r": role},
        )
    for plant in plants:
        await session.execute(
            text("INSERT INTO user_plants (group_id, company_id, user_id, plant_id) VALUES (:g, :c, :u, :p)"),
            {"g": group, "c": company, "u": uid, "p": plant},
        )
    await session.execute(
        text(
            "INSERT INTO consent_records (tier, group_id, company_id, person_type, person_id, purpose,"
            " notice_version, given_by, record_type, record_id) VALUES (:t, :g, :c, 'user', :p, :pu, :v,"
            " :p, 'users', :p)"
        ),
        {"t": tier, "g": group, "c": company, "p": uid, "pu": PURPOSE, "v": notice_version},
    )
    return uid


async def _platform_part() -> tuple[UUID, UUID, int] | None:
    """Notice, platform admin, group, companies, insurers. None if the demo already exists."""
    async with tenant_session(_platform()) as s:
        if (await s.execute(text("SELECT 1 FROM groups WHERE alias = 'DEMO'"))).first():
            return None
        version = (
            await s.execute(
                text(
                    "UPDATE consent_notices SET text = :t, effective_from = current_date - 1"
                    " WHERE purpose = :p AND effective_from IS NULL AND deleted_at IS NULL"
                    " RETURNING version"
                ),
                {"t": NOTICE_TEXT, "p": PURPOSE},
            )
        ).scalar()
        if version is None:  # a notice is already published (a previous partial run, or a real one)
            version = (
                await s.execute(
                    text(
                        "SELECT max(version) FROM consent_notices WHERE purpose = :p"
                        " AND effective_from IS NOT NULL"
                    ),
                    {"p": PURPOSE},
                )
            ).scalar()
        if version is None:
            raise Refused("No consent notice exists to record demo consent against.")
        admin = await _user(
            s, tier="platform", name="Demo Platform Admin", local="platform", group=None, company=None,
            is_admin=True, notice_version=version, back=_platform(),
        )  # fmt: skip
        group = uuid4()
        await s.execute(
            text("INSERT INTO groups (id, name, alias, is_demo) VALUES (:i, 'Demo Group', 'DEMO', true)"),
            {"i": group},
        )
        insurers = []
        for name in ("Insurer A", "Insurer B"):
            iid = uuid4()
            await s.execute(
                text("INSERT INTO insurers (id, name, default_claims_email) VALUES (:i, :n, :e)"),
                {"i": iid, "n": name, "e": f"claims.{name[-1].lower()}@insurer.example"},
            )
            insurers.append(iid)
    return group, admin, version


async def _group_part(group: UUID, version: int) -> tuple[UUID, UUID]:
    """The group admin creates the companies and asks for their subscriptions; Platform activates them."""
    ctx = TenantContext(user_id=None, tier="group", group_id=group, is_admin=True)
    async with tenant_session(ctx) as s:
        gadmin = await _user(
            s, tier="group", name="Demo Group Admin", local="group.admin", group=group, company=None,
            is_admin=True, notice_version=version, back=ctx,
        )  # fmt: skip
        ctx = TenantContext(user_id=gadmin, tier="group", group_id=group, is_admin=True)
        await apply_context(s, ctx)
        ids = []
        for name, alias in (("Demo Company A", "DEMOA"), ("Demo Company B", "DEMOB")):
            cid = uuid4()
            ids.append(cid)
            await s.execute(
                text(
                    "INSERT INTO companies (id, group_id, name, alias, is_demo) VALUES (:i, :g, :n, :a, true)"
                ),
                {"i": cid, "g": group, "n": name, "a": alias},
            )
            await s.execute(
                text("INSERT INTO allowed_email_domains (group_id, company_id, domain) VALUES (:g, :c, :d)"),
                {"g": group, "c": cid, "d": DOMAIN},
            )
            await s.execute(
                text(
                    "INSERT INTO subscriptions (group_id, company_id, status, requested_by)"
                    " VALUES (:g, :c, 'requested', :u)"
                ),
                {"g": group, "c": cid, "u": gadmin},
            )
    return ids[0], ids[1]


async def _activate(admin: UUID) -> None:
    async with tenant_session(TenantContext(user_id=admin, tier="platform", is_admin=True)) as s:
        await s.execute(
            text(
                "UPDATE subscriptions SET status = 'active', starts_on = :f, ends_on = :t, approved_by = :u"
                " WHERE status = 'requested' AND group_id = (SELECT id FROM groups WHERE alias = 'DEMO')"
            ),
            {"f": date.today() - timedelta(days=30), "t": date.today() + timedelta(days=335), "u": admin},
        )


async def _company_part(group: UUID, company: UUID, alias: str, version: int, full: bool) -> None:
    ctx = TenantContext(user_id=None, tier="company", group_id=group, company_id=company, is_admin=True)
    async with tenant_session(ctx) as s:
        roles: dict[str, UUID] = {}
        for name, plant_scoped, perms in STARTING_ROLES:
            rid = uuid4()
            roles[name] = rid
            await s.execute(
                text(
                    "INSERT INTO roles (id, group_id, company_id, name, plant_scoped) VALUES (:i,:g,:c,:n,:p)"
                ),
                {"i": rid, "g": group, "c": company, "n": name, "p": plant_scoped},
            )
            for code in sorted(perms):
                await s.execute(
                    text(
                        "INSERT INTO role_permissions (group_id, company_id, role_id, permission_code)"
                        " VALUES (:g, :c, :r, :p)"
                    ),
                    {"g": group, "c": company, "r": rid, "p": code},
                )
        plant_codes: tuple[tuple[str, str], ...] = (("1000", "Nagpur works"),)
        if full:
            plant_codes = (("1000", "Pune works"), ("2000", "Chennai works"), ("3000", "Indore works"))
        plants: dict[str, UUID] = {}
        locations: dict[str, UUID] = {}
        for code, name in plant_codes:
            pid = uuid4()
            plants[code] = pid
            await s.execute(
                text(
                    "INSERT INTO plants (id, group_id, company_id, erp_plant_code, name, address)"
                    " VALUES (:i, :g, :c, :k, :n, 'Demo address')"
                ),
                {"i": pid, "g": group, "c": company, "k": code, "n": name},
            )
            lid = uuid4()
            locations[code] = lid
            await s.execute(
                text(
                    "INSERT INTO storage_locations (id, group_id, company_id, plant_id, erp_code, name)"
                    " VALUES (:i, :g, :c, :p, 'WH01', 'Main warehouse')"
                ),
                {"i": lid, "g": group, "c": company, "p": pid},
            )
        low = alias.lower()

        async def person(
            name: str, local: str, admin: bool, role: str | None, plant: tuple[str, ...] = ()
        ) -> UUID:
            return await _user(
                s, tier="company", name=name, local=f"{low}.{local}", group=group, company=company,
                is_admin=admin, notice_version=version, back=ctx, roles=(roles[role],) if role else (),
                plants=tuple(plants[p] for p in plant),
            )  # fmt: skip

        await person("Demo Company Admin", "admin", True, None)
        if full:
            coordinator = await person("Demo Coordinator", "coordinator", False, "Insurance coordinator")
            await person("Demo Plant Reporter", "reporter", False, "Plant reporter", ("1000",))
            await person("Demo Finance", "finance", False, "Finance")
            await person("Demo Management", "management", False, "Management")
        else:
            coordinator = None
        await _policies(s, group, company, alias, plants, locations, coordinator)


async def _policies(
    s: AsyncSession,
    group: UUID,
    company: UUID,
    alias: str,
    plants: dict[str, UUID],
    locations: dict[str, UUID],
    coordinator: UUID | None,
) -> None:
    types = {r.code: r.id for r in (await s.execute(text("SELECT id, code FROM policy_types"))).all()}
    ins = {r.name: r.id for r in (await s.execute(text("SELECT id, name FROM insurers"))).all()}
    start = date.today() - timedelta(days=90)
    end = start + timedelta(days=365)
    ids = list(plants.values())
    fire: list[Line] = [("asset", None, None, Decimal("30000000"), p) for p in ids[:2]]
    fire.append(("asset", None, None, Decimal("20000000"), ids[-1]))
    stock: list[Line] = [
        ("stock", "RM", locations[c], Decimal("5000000"), plants[c]) for c in list(plants)[:2]
    ]
    specs: list[tuple[str, str, str, Decimal, Decimal, str, list[Line]]] = [
        (f"{alias}-FIRE-001", "FIRE", "Insurer A", Decimal("50000000"), Decimal("120000"), "quarterly", fire),
        (f"{alias}-STOCK-001", "STOCK", "Insurer B", Decimal("20000000"), Decimal("60000"), "annual", stock),
    ]  # fmt: skip
    for no, code, insurer, si, premium, freq, lines in specs:
        pid = uuid4()
        await s.execute(
            text(
                "INSERT INTO policies (id, group_id, company_id, policy_no, policy_type_id, insurer_id,"
                " period_from, period_to, renewal_date, sum_insured, deductible, premium_total,"
                " premium_frequency, intimation_days, document_days, survey_days, coordinator_user_id,"
                " status)"
                " VALUES (:i,:g,:c,:no,:t,:ins,:f,:to,:to,:si,10000,:pr,:fr,3,30,7,:co,'active')"
            ),
            {"i": pid, "g": group, "c": company, "no": no, "t": types[code], "ins": ins[insurer], "f": start,
             "to": end, "si": si, "pr": premium, "fr": freq, "co": coordinator},
        )  # fmt: skip
        for basis, category, loc, amount, plant in lines:
            await s.execute(
                text(
                    "INSERT INTO policy_coverage (group_id, company_id, plant_id, policy_id,"
                    " storage_location_id, stock_category, basis, sum_insured)"
                    " VALUES (:g,:c,:pl,:p,:loc,:sc,:b,:s)"
                ),
                {"g": group, "c": company, "pl": plant, "p": pid, "loc": loc, "sc": category, "b": basis,
                 "s": amount},
            )  # fmt: skip
        for item in build_schedule(premium, freq, start, end):
            await s.execute(
                text(
                    "INSERT INTO premium_instalments (group_id, company_id, policy_id, instalment_no,"
                    " due_date, amount) VALUES (:g,:c,:p,:n,:d,:a)"
                ),
                {"g": group, "c": company, "p": pid, "n": item.no, "d": item.due, "a": item.amount},
            )


async def seed_demo() -> bool:
    env = get_settings().env
    if env not in ALLOWED_ENVS:
        raise Refused(f"Demo data is never created in '{env}'. It is for the local stack only.")
    first = await _platform_part()
    if first is None:
        return False
    group, admin, version = first
    a, b = await _group_part(group, version)
    await _activate(admin)
    await _company_part(group, a, "DEMOA", version, full=True)
    await _company_part(group, b, "DEMOB", version, full=False)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["demo"])
    ap.parse_args()
    try:
        created = asyncio.run(seed_demo())
    except Refused as exc:
        print(f"not seeded: {exc}", file=sys.stderr)
        return 1
    if not created:
        print("Demo group DEMO already exists. Nothing changed.")
        return 0
    print(
        "Demo data created: group DEMO; companies DEMOA, DEMOB.\n"
        f"Sign in as e.g. platform@{DOMAIN}, group.admin@{DOMAIN}, demoa.admin@{DOMAIN}, "
        f"demoa.coordinator@{DOMAIN}.\nPassword: {DEMO_PASSWORD}   Authenticator secret: {DEMO_TOTP}\n"
        "These are public demo credentials for the local stack only."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
