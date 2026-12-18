"""Per-scope data keys. One AES-256 key per company, per group and for the platform tier, wrapped by KMS
(or the local wrapper) and stored in data_keys under RLS. The wrapped key is always read from the
database; only the KMS unwrap is cached (keyed by the wrapped bytes, for a short time), so a key whose
creating transaction rolled back can never be used."""

import os
import time
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import Tier
from app.core.crypto import FieldCipher, KeyWrapper, get_wrapper

PLATFORM_SCOPE_ID = UUID(int=1)
CACHE_SECONDS = 300
_cache: dict[tuple[UUID, bytes], tuple[float, bytes]] = {}


def scope_of(tier: Tier, group_id: UUID | None, company_id: UUID | None) -> tuple[Tier, UUID]:
    """The key scope that protects a person's data."""
    if tier == "company" and company_id is not None:
        return "company", company_id
    if tier == "group" and group_id is not None:
        return "group", group_id
    return "platform", PLATFORM_SCOPE_ID


def clear_cache() -> None:
    _cache.clear()


async def data_key(
    session: AsyncSession, scope: Tier, scope_id: UUID, *, wrapper: KeyWrapper | None = None
) -> bytes:
    wrap = wrapper or get_wrapper()
    row = (
        await session.execute(text("SELECT wrapped_key FROM data_keys WHERE scope_id = :s"), {"s": scope_id})
    ).first()
    if row is None:
        key = os.urandom(32)
        await session.execute(
            text(
                "INSERT INTO data_keys (scope, scope_id, wrapped_key) VALUES (:k, :s, :w)"
                " ON CONFLICT (scope_id) DO NOTHING"
            ),
            {"k": scope, "s": scope_id, "w": await wrap.wrap(key, scope_id)},
        )
        row = (
            await session.execute(
                text("SELECT wrapped_key FROM data_keys WHERE scope_id = :s"), {"s": scope_id}
            )
        ).one()
    blob = bytes(row.wrapped_key)
    hit = _cache.get((scope_id, blob))
    if hit is not None and hit[0] > time.monotonic():
        return hit[1]
    key = await wrap.unwrap(blob, scope_id)
    _cache[(scope_id, blob)] = (time.monotonic() + CACHE_SECONDS, key)
    return key


async def cipher_for(
    session: AsyncSession, scope: Tier, scope_id: UUID, *, wrapper: KeyWrapper | None = None
) -> FieldCipher:
    return FieldCipher(await data_key(session, scope, scope_id, wrapper=wrapper), scope_id)
