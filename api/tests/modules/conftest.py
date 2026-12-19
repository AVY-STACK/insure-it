"""API test harness: a real app on a real database. Users are inserted as the superuser with real
encryption; tokens are minted for speed, and the sign-in tests walk the real endpoints."""

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import count
from uuid import UUID, uuid4

import asyncpg
import httpx
import pyotp
import pytest

from app.core.config import get_settings
from app.core.crypto import FieldCipher, LocalKeyWrapper, email_hmac
from app.core.keys import PLATFORM_SCOPE_ID, clear_cache
from app.core.mail import RecordingMailSender
from app.core.passwords import hash_password
from app.core.ratelimit import InMemoryRateLimitStore, RateLimiter
from app.core.tokens import issue_token
from app.main import create_app

PASSWORD = "Correct-Horse-9-Battery"
_n = count(1)
ORIGIN = get_settings().app_origin


@dataclass
class Person:
    id: UUID
    tier: str
    group: UUID | None
    company: UUID | None
    email: str
    totp: str
    family: UUID

    def headers(self, company: UUID | None = None) -> dict[str, str]:
        h = {"Authorization": "Bearer " + issue_token(user_id=self.id, session_id=self.family)}
        if company:
            h["X-Company-Id"] = str(company)
        return h

    def code(self) -> str:
        return pyotp.TOTP(self.totp).now()


@dataclass
class Org:
    group: UUID
    company: UUID
    alias: str
    group_alias: str


class Seeder:
    def __init__(self, su: asyncpg.Connection) -> None:
        self.su = su
        self._wrapper = LocalKeyWrapper(get_settings().local_master_key.get_secret_value())

    async def cipher(self, scope: str, scope_id: UUID) -> FieldCipher:
        row = await self.su.fetchrow("SELECT wrapped_key FROM data_keys WHERE scope_id=$1", scope_id)
        if row is None:
            key = os.urandom(32)
            await self.su.execute(
                "INSERT INTO data_keys(scope,scope_id,wrapped_key) VALUES($1,$2,$3)",
                scope, scope_id, await self._wrapper.wrap(key, scope_id),
            )  # fmt: skip
        else:
            key = await self._wrapper.unwrap(bytes(row["wrapped_key"]), scope_id)
        return FieldCipher(key, scope_id)

    async def org(self, domain: str = "acme.example") -> Org:
        g, c = uuid4(), uuid4()
        ga, ca = f"G{next(_n)}{g.hex}"[:10].upper(), f"C{next(_n)}{c.hex}"[:10].upper()
        await self.su.execute("INSERT INTO groups(id,name,alias) VALUES($1,'Group',$2)", g, ga)
        await self.su.execute(
            "INSERT INTO companies(id,group_id,name,alias) VALUES($1,$2,'Company',$3)", c, g, ca
        )
        await self.su.execute(
            "INSERT INTO allowed_email_domains(group_id,company_id,domain) VALUES($1,$2,$3)", g, c, domain
        )
        approver = await self.su.fetchval("SELECT id FROM users WHERE tier='platform' LIMIT 1")
        if approver is None:
            approver = (await self.user("platform", None)).id
        await self.su.execute(
            "INSERT INTO subscriptions(group_id,company_id,status,starts_on,ends_on,approved_by)"
            " VALUES($1,$2,'active',$3,$4,$5)",
            g, c, date.today() - timedelta(days=1), date.today() + timedelta(days=300), approver,
        )  # fmt: skip
        return Org(g, c, ca, ga)

    async def user(
        self,
        tier: str,
        org: Org | None = None,
        *,
        admin: bool = True,
        email: str | None = None,
        password: str | None = PASSWORD,
        mfa: bool = True,
        status: str = "active",
        permissions: tuple[str, ...] = (),
        plant_scoped: bool = False,
        plants: tuple[UUID, ...] = (),
    ) -> Person:
        uid, secret = uuid4(), pyotp.random_base32()
        group = org.group if org and tier != "platform" else None
        company = org.company if org and tier == "company" else None
        scope, scope_id = (
            ("company", company)
            if company
            else ("group", group)
            if group
            else ("platform", PLATFORM_SCOPE_ID)
        )
        assert scope_id is not None
        cipher = await self.cipher(scope, scope_id)
        email = (
            email or f"user{next(_n)}.{uid.hex[:6]}@{'acme.example' if tier == 'company' else 'avy.example'}"
        )
        await self.su.execute(
            "INSERT INTO "
            "users(id,tier,group_id,company_id,is_admin,name_enc,email_enc,email_hmac,password_hash,"
            "totp_secret_enc,mfa_enabled,status,password_changed_at,first_signin_at)"
            " VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,now(),now())",
            uid, tier, group, company, admin or tier != "company", cipher.encrypt("name", "Test Person"),
            cipher.encrypt("email", email), email_hmac(email), hash_password(password) if password else None,
            cipher.encrypt("totp", secret) if mfa else None, mfa, status,
        )  # fmt: skip
        if permissions and company:
            role = uuid4()
            await self.su.execute(
                "INSERT INTO roles(id,group_id,company_id,name,plant_scoped) VALUES($1,$2,$3,$4,$5)",
                role, group, company, f"R{role.hex[:8]}", plant_scoped,
            )  # fmt: skip
            for p in permissions:
                await self.su.execute(
                    "INSERT INTO role_permissions(group_id,company_id,role_id,permission_code) "
                    "VALUES($1,$2,$3,$4)",
                    group,
                    company,
                    role,
                    p,
                )
            await self.su.execute(
                "INSERT INTO user_roles(group_id,company_id,user_id,role_id) VALUES($1,$2,$3,$4)",
                group,
                company,
                uid,
                role,
            )
            for plant in plants:
                await self.su.execute(
                    "INSERT INTO user_plants(group_id,company_id,user_id,plant_id) VALUES($1,$2,$3,$4)",
                    group,
                    company,
                    uid,
                    plant,
                )
        family = uuid4()
        await self.su.execute(
            "INSERT INTO refresh_tokens(user_id,family_id,token_hash,expires_at)"
            " VALUES($1,$2,$3,now()+interval '7 days')",
            uid, family, uuid4().bytes,
        )  # fmt: skip
        return Person(uid, tier, group, company, email, secret, family)


@pytest.fixture
async def seed(su: asyncpg.Connection) -> Seeder:
    clear_cache()
    return Seeder(su)


@pytest.fixture
def mailer() -> RecordingMailSender:
    return RecordingMailSender()


@pytest.fixture
async def client(mailer: RecordingMailSender) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    app.state.mailer = mailer
    app.state.limiter = RateLimiter(InMemoryRateLimitStore())
    ip = f"10.{next(_n) % 250}.{uuid4().int % 250}.{uuid4().int % 250}"
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False, client=(ip, 5000))
    async with httpx.AsyncClient(
        transport=transport, base_url="https://api.test", headers={"Origin": ORIGIN}
    ) as c:
        c.app = app  # type: ignore[attr-defined]
        yield c


async def set_notice(su: asyncpg.Connection, published: bool, purpose: str = "run_insurance_claims") -> None:
    """The published-notice guard is a trigger; only the superuser fixture may turn it off to reset state."""
    await su.execute("ALTER TABLE consent_notices DISABLE TRIGGER trg_published")
    await su.execute(
        "UPDATE consent_notices SET effective_from = $1, text = 'Demo notice text' WHERE purpose = $2",
        date.today() - timedelta(days=1) if published else None, purpose,
    )  # fmt: skip
    await su.execute("DELETE FROM consent_records WHERE purpose = $1 AND notice_version > 1", purpose)
    await su.execute("DELETE FROM consent_notices WHERE purpose = $1 AND version > 1", purpose)
    await su.execute("ALTER TABLE consent_notices ENABLE TRIGGER trg_published")


@pytest.fixture
async def notice(su: asyncpg.Connection) -> AsyncIterator[None]:
    """Notice v1 published (demo text), as the demo seed does. Reset to unpublished afterwards."""
    await set_notice(su, True)
    yield
    await set_notice(su, False)


@pytest.fixture
async def no_notice(su: asyncpg.Connection) -> None:
    await set_notice(su, False)


CONSENT = {"notice_version": 1, "purpose": "run_insurance_claims"}
