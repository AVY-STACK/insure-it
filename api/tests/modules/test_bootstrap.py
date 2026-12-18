"""scripts/seed.py: the first Platform Admin (no consent yet, invited by e-mail, only once)."""

import re
from uuid import UUID

import asyncpg
import httpx
import pytest

from app.core.errors import Problem
from app.core.mail import RecordingMailSender
from app.modules.users.bootstrap import create_platform_admin


async def test_first_platform_admin_is_invited_by_mail_and_only_once(
    su: asyncpg.Connection, client: httpx.AsyncClient, mailer: RecordingMailSender
) -> None:
    await su.execute("ALTER TABLE users DISABLE TRIGGER trg_keep_one_admin")
    hidden = [
        r["id"] for r in await su.fetch("SELECT id FROM users WHERE tier='platform' AND deleted_at IS NULL")
    ]
    await su.execute("UPDATE users SET deleted_at=now() WHERE id = ANY($1)", hidden)
    await su.execute("ALTER TABLE users ENABLE TRIGGER trg_keep_one_admin")
    try:
        uid = await create_platform_admin("Seed Person", "seed.person@avy.example", mailer)
        await _checks(su, client, mailer, uid)
    finally:
        await su.execute("ALTER TABLE users DISABLE TRIGGER trg_keep_one_admin")
        await su.execute("UPDATE users SET deleted_at=NULL WHERE id = ANY($1)", hidden)
        await su.execute("ALTER TABLE users ENABLE TRIGGER trg_keep_one_admin")


async def _checks(
    su: asyncpg.Connection, client: httpx.AsyncClient, mailer: RecordingMailSender, uid: UUID
) -> None:
    row = await su.fetchrow(
        "SELECT tier, is_admin, status, password_hash, email_enc FROM users WHERE id=$1", uid
    )
    assert row is not None and (row["tier"], row["is_admin"], row["status"]) == ("platform", True, "invited")
    assert row["password_hash"] is None and b"seed.person" not in bytes(row["email_enc"])
    assert await su.fetchval("SELECT count(*) FROM consent_records WHERE person_id=$1", uid) == 0
    assert (
        await su.fetchval("SELECT count(*) FROM audit_log WHERE action='users.create' AND entity_id=$1", uid)
        == 1
    )
    msg = mailer.last("invite")
    token = re.search(r"#t=([\w-]+)", msg.body)
    assert msg.to == "seed.person@avy.example" and token is not None
    info = await client.post("/api/v1/auth/invite/info", json={"token": token.group(1)})
    assert info.status_code == 200
    with pytest.raises(Problem) as exc:
        await create_platform_admin("Second", "second@avy.example", mailer)
    assert exc.value.code == "already_seeded" and len(mailer.sent) == 1


async def test_invalid_email_is_refused(mailer: RecordingMailSender) -> None:
    with pytest.raises(Problem) as exc:
        await create_platform_admin("Seed Person", "not-an-email", mailer)
    assert exc.value.status == 422 and mailer.sent == []
