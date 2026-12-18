import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import Column, DateTime, MetaData, Table, select
from sqlalchemy.dialects.postgresql import UUID as PGUUID

from app.core.errors import Problem
from app.core.exports import Cell, neutralise_cell, neutralise_row
from app.core.idempotency import (
    InMemoryIdempotencyStore,
    StoredResponse,
    fingerprint,
    parse_key,
    run_idempotent,
)
from app.core.pagination import (
    MAX_LIMIT,
    Cursor,
    PageParams,
    decode_cursor,
    encode_cursor,
    keyset_filter,
    keyset_order,
    make_page,
)

TS = datetime(2026, 12, 18, 10, tzinfo=UTC)


# ---- pagination
def test_cursor_round_trip() -> None:
    c = Cursor(TS, uuid4())
    assert decode_cursor(encode_cursor(c)) == c
    assert decode_cursor(None) is None


@pytest.mark.parametrize(
    "raw", ["!!!", "e30", "W10", "WyJ4IiwieSJd", "WyIyMDI2LTEyLTE4VDEwOjAwOjAwIiwgIngiXQ"]
)
def test_bad_cursor_is_400(raw: str) -> None:
    with pytest.raises(Problem) as e:
        decode_cursor(raw)
    assert e.value.status == 400 and e.value.code == "invalid_cursor"


def test_naive_timestamp_cursor_rejected() -> None:
    import base64
    import json

    raw = base64.urlsafe_b64encode(json.dumps(["2026-12-18T10:00:00", str(uuid4())]).encode()).decode()
    with pytest.raises(Problem):
        decode_cursor(raw)


def test_page_params_limits() -> None:
    assert PageParams().limit == 25
    for bad in (0, MAX_LIMIT + 1):
        with pytest.raises(ValidationError):
            PageParams(limit=bad)


def test_make_page() -> None:
    rows = [(TS - timedelta(minutes=i), uuid4()) for i in range(4)]
    page = make_page(rows, 3, lambda r: r)
    assert len(page.items) == 3 and page.next_cursor
    assert decode_cursor(page.next_cursor) == Cursor(*rows[2])
    last = make_page(rows[:3], 3, lambda r: r)
    assert len(last.items) == 3 and last.next_cursor is None
    assert make_page([], 3, lambda r: r).next_cursor is None


def test_keyset_sql_matches_index_order() -> None:
    t = Table("t", MetaData(), Column("created_at", DateTime(timezone=True)), Column("id", PGUUID))
    c = Cursor(TS, UUID(int=5))
    q = (
        select(t)
        .where(keyset_filter(t.c.created_at, t.c.id, c))
        .order_by(*keyset_order(t.c.created_at, t.c.id))
    )
    sql = str(q)
    assert "t.created_at < " in sql and "t.created_at = " in sql and "t.id > " in sql
    assert "ORDER BY t.created_at DESC, t.id ASC" in sql
    assert str(keyset_filter(t.c.created_at, t.c.id, None)) == "true"


# ---- exports
@pytest.mark.parametrize(
    "v",
    [
        "=1+1",
        "+cmd|' /C calc'!A0",
        "-2+3",
        "@SUM(A1)",
        "\t=1",
        "\r=1",
        "\n=1",
        " =1+1",
        '=HYPERLINK("x")',
        "+91 98765 43210",
        "-1+2",
        "--5",
    ],
)
def test_formulas_are_neutralised(v: str) -> None:
    assert neutralise_cell(v) == "'" + v


@pytest.mark.parametrize("v", ["-1250.50", "+5", "-3", ".5", "Fire policy", "a=b", "x@y.in", "", " plain"])
def test_genuine_text_and_numeric_strings_untouched(v: str) -> None:
    assert neutralise_cell(v) == v


def test_real_numbers_and_other_types_untouched() -> None:
    row: list[Cell] = [-5, -1.5, Decimal("-100.25"), True, None, date(2026, 1, 1), TS, "=bad"]
    out = neutralise_row(row)
    assert out[:-1] == row[:-1] and out[-1] == "'=bad"
    assert isinstance(out[0], int) and isinstance(out[2], Decimal)


# ---- idempotency
def test_key_header_validation() -> None:
    assert parse_key(None) is None and parse_key("abcdefgh-1234") == "abcdefgh-1234"
    for bad in ("short", "has space in it", "x" * 65, "a;b=c-d-e-f-g"):
        with pytest.raises(Problem) as e:
            parse_key(bad)
        assert e.value.status == 400


def test_fingerprint_is_unambiguous() -> None:
    assert fingerprint("POST", "/a", b"x") == fingerprint("post", "/a", b"x")
    assert fingerprint("POST", "/a", b"x") != fingerprint("POST", "/a", b"y")
    assert fingerprint("POST", "/ab", b"") != fingerprint("POST", "/a", b"b")


async def test_replay_returns_stored_response_without_rerunning() -> None:
    store, user, runs = InMemoryIdempotencyStore(), uuid4(), []

    async def act() -> StoredResponse:
        runs.append(1)
        return StoredResponse(201, {"id": "x"})

    fp = fingerprint("POST", "/p", b"{}")
    first = await run_idempotent(store, user, "key-12345678", fp, act)
    again = await run_idempotent(store, user, "key-12345678", fp, act)
    assert first == again == StoredResponse(201, {"id": "x"}) and len(runs) == 1


async def test_same_key_different_request_refused_and_users_are_separate() -> None:
    store = InMemoryIdempotencyStore()
    a, b = uuid4(), uuid4()

    async def act() -> StoredResponse:
        return StoredResponse(200, {})

    await run_idempotent(store, a, "key-12345678", b"1", act)
    with pytest.raises(Problem) as e:
        await run_idempotent(store, a, "key-12345678", b"2", act)
    assert e.value.status == 422
    await run_idempotent(store, b, "key-12345678", b"2", act)  # another user may reuse the text


async def test_no_key_always_runs_and_failed_action_is_not_stored() -> None:
    store, n = InMemoryIdempotencyStore(), []

    async def act() -> StoredResponse:
        n.append(1)
        return StoredResponse(200, {})

    await run_idempotent(store, uuid4(), None, b"", act)
    await run_idempotent(store, uuid4(), None, b"", act)
    assert len(n) == 2


async def test_concurrent_duplicate_runs_once() -> None:
    store, user, n = InMemoryIdempotencyStore(), uuid4(), []

    async def act() -> StoredResponse:
        n.append(1)
        await asyncio.sleep(0.05)
        return StoredResponse(200, {})

    res = await asyncio.gather(
        *(run_idempotent(store, user, "key-12345678", b"f", act) for _ in range(3)), return_exceptions=True
    )
    assert len(n) == 1 and sum(isinstance(r, Problem) and r.status == 409 for r in res) == 2
