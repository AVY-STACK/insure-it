"""Audit writer: one INSERT in the caller's transaction, so the record commits or rolls back with the change.

The audit_log insert policy lets a user write rows they cannot read back (read rights depend on tier and
scope). The INSERT therefore never uses RETURNING: PostgreSQL would apply the SELECT policy to the
returned row and fail. Ids are not returned."""

import ipaddress
import json
import re
from collections.abc import Mapping
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import TenantContext
from app.core.jsontypes import JsonValue

MASK = "***"
_ALWAYS = frozenset({"email", "phone", "mobile", "full_name", "first_name", "last_name", "otp", "dob"})
_USER_ENTITIES = frozenset({"user", "users", "invite", "invites"})
_SENSITIVE_PART = re.compile(r"password|token|secret|recovery|_enc$|_hmac$|_hash$|^totp")
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def _is_personal(key: str, entity_type: str) -> bool:
    k = key.lower()
    return k in _ALWAYS or bool(_SENSITIVE_PART.search(k)) or (k == "name" and entity_type in _USER_ENTITIES)


def mask(value: JsonValue, entity_type: str = "") -> JsonValue:
    """Return a copy with personal fields replaced. Keys decide for objects; any string that looks like
    an e-mail address is masked wherever it appears."""
    if isinstance(value, dict):
        return {k: MASK if _is_personal(k, entity_type) else mask(v, entity_type) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v, entity_type) for v in value]
    if isinstance(value, str) and _EMAIL.search(value):
        return MASK
    return value


_INSERT = text(
    "INSERT INTO audit_log (id, actor_id, actor_tier, support_session, group_id, company_id, action,"
    " entity_type, entity_id, before, after, ip, request_id) VALUES (:id, :actor_id, :actor_tier,"
    " :support, :group_id, :company_id, :action, :entity_type, :entity_id,"
    " CAST(CAST(:before AS text) AS jsonb), CAST(CAST(:after AS text) AS jsonb),"
    " CAST(CAST(:ip AS text) AS inet), :request_id)"
)


def _ip(raw: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address(raw)) if raw else None
    except ValueError:
        return None


def _json(value: Mapping[str, JsonValue] | None, entity_type: str) -> str | None:
    return None if value is None else json.dumps(mask(dict(value), entity_type), separators=(",", ":"))


async def write_audit(
    session: AsyncSession,
    ctx: TenantContext,
    *,
    action: str,
    entity_type: str,
    entity_id: UUID | None = None,
    before: Mapping[str, JsonValue] | None = None,
    after: Mapping[str, JsonValue] | None = None,
    group_id: UUID | None = None,
    company_id: UUID | None = None,
) -> None:
    """Actor, tier, IP and request id come from `ctx`. `group_id`/`company_id` name the record's scope
    and default to the actor's own; a platform user acting inside a company (support grant) passes the
    company, which also marks the row as a support session. The database policy re-checks the scope."""
    target_company = company_id or ctx.company_id
    await session.execute(
        _INSERT,
        {
            "id": uuid4(),
            "actor_id": ctx.user_id,
            "actor_tier": ctx.tier,
            "support": ctx.tier == "platform" and company_id is not None,
            "group_id": group_id or ctx.group_id,
            "company_id": target_company,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "before": _json(before, entity_type),
            "after": _json(after, entity_type),
            "ip": _ip(ctx.ip),
            "request_id": ctx.request_id,
        },
    )
