"""Idempotency-Key support for mutating endpoints.

A retry with the same key and the same request replays the stored response instead of repeating the work;
the same key with a different request is refused. Keys are per user.

A PostgreSQL store needs (RLS: user_id = app_user_id(); grants SELECT, INSERT, UPDATE; purge rows older than
24 hours):

    idempotency_keys(user_id uuid NOT NULL, key text NOT NULL, fingerprint bytea NOT NULL,
                     status_code integer, response jsonb, created_at timestamptz NOT NULL DEFAULT now(),
                     PRIMARY KEY (user_id, key))

`claim` is INSERT ... ON CONFLICT DO NOTHING inside the endpoint's own transaction. A concurrent duplicate
blocks on the primary key until the first transaction commits (the response is saved in that transaction),
then reads the stored response."""

import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.core.errors import Problem
from app.core.jsontypes import JsonObject

_KEY = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


@dataclass(frozen=True, slots=True)
class StoredResponse:
    status_code: int
    body: JsonObject


class IdempotencyStore(Protocol):
    async def claim(self, user_id: UUID, key: str, fingerprint: bytes) -> StoredResponse | None:
        """None: first use, the key is now claimed. A response: replay it.
        Raises KeyReused when the key was used for a different request."""
        ...

    async def save(self, user_id: UUID, key: str, response: StoredResponse) -> None: ...


class KeyReused(Exception):
    pass


def parse_key(header: str | None) -> str | None:
    """Validate the Idempotency-Key header. Absent is allowed (None); malformed is a 400."""
    if header is None:
        return None
    if not _KEY.match(header):
        raise Problem(400, "invalid_idempotency_key", "Idempotency-Key must be 8-64 letters, digits, _ or -.")
    return header


def fingerprint(method: str, path: str, body: bytes) -> bytes:
    h = hashlib.sha256()
    for part in (method.upper().encode(), path.encode(), body):
        h.update(len(part).to_bytes(8, "big") + part)
    return h.digest()


async def run_idempotent(
    store: IdempotencyStore,
    user_id: UUID,
    key: str | None,
    request_fingerprint: bytes,
    action: Callable[[], Awaitable[StoredResponse]],
) -> StoredResponse:
    if key is None:
        return await action()
    try:
        replay = await store.claim(user_id, key, request_fingerprint)
    except KeyReused as exc:
        raise Problem(
            422, "idempotency_key_reused", "This Idempotency-Key was used for a different request."
        ) from exc
    if replay is not None:
        return replay
    result = await action()
    await store.save(user_id, key, result)
    return result


class InMemoryIdempotencyStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[UUID, str], tuple[bytes, StoredResponse | None]] = {}
        self._lock = asyncio.Lock()

    async def claim(self, user_id: UUID, key: str, fingerprint: bytes) -> StoredResponse | None:
        async with self._lock:
            row = self._rows.get((user_id, key))
            if row is None:
                self._rows[(user_id, key)] = (fingerprint, None)
                return None
            if row[0] != fingerprint:
                raise KeyReused
            if row[1] is None:  # first request still running: the SQL store would wait for its commit
                raise Problem(409, "idempotent_request_in_progress", "The original request is still running.")
            return row[1]

    async def save(self, user_id: UUID, key: str, response: StoredResponse) -> None:
        async with self._lock:
            self._rows[(user_id, key)] = (self._rows[(user_id, key)][0], response)
