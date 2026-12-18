"""The ORM must match the migrated database, and must work under RLS."""

import re
from datetime import date
from typing import Any, get_args, get_type_hints
from uuid import UUID, uuid4

import asyncpg
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Mapped

from app.core.context import TenantContext
from app.core.db import get_engine, tenant_session
from app.models import AuditLog, Base, Insurer, Notification, Plant, Policy, PolicyType
from tests.conftest import API
from tests.rls.test_access import add_user
from tests.rls.test_base_rls import World, world

__all__ = ["world"]

# Only the numbering function touches this table.
UNMAPPED = {"number_counters", "alembic_version", "rate_limit_counters", "idempotency_keys"}
TYPES = {
    "Uuid": {"uuid"},
    "Text": {"text"},
    "LargeBinary": {"bytea"},
    "DateTime": {"timestamptz"},
    "Date": {"date"},
    "Numeric": {"numeric"},
    "Boolean": {"bool"},
    "Integer": {"int4"},
    "SmallInteger": {"int2"},
    "BigInteger": {"int8"},
    "JSONB": {"jsonb"},
    "INET": {"inet"},
    "ARRAY": {"_text"},
}


async def test_models_match_the_database(su: asyncpg.Connection) -> None:
    rows = await su.fetch(
        "SELECT table_name t, column_name c, udt_name u, is_nullable='YES' AS n, numeric_scale s"
        " FROM information_schema.columns WHERE table_schema='public'"
    )
    db = {(r["t"], r["c"]): (r["u"], r["n"], r["s"]) for r in rows if r["t"] not in UNMAPPED}
    orm = {(t.name, c.name): c for t in Base.metadata.tables.values() for c in t.columns}
    assert set(db) == set(orm)
    for key, col in orm.items():
        udt, nullable, scale = db[key]
        assert udt in TYPES[type(col.type).__name__], key
        assert nullable == col.nullable, key
        if udt == "numeric":
            assert scale == getattr(col.type, "scale", None), key


async def test_erd_lists_every_table(su: asyncpg.Connection) -> None:
    text = (API.parent / "docs" / "erd.md").read_text()
    drawn = set(re.findall(r"^  (\w+) \{$", text, re.MULTILINE))
    rows = await su.fetch("SELECT tablename FROM pg_tables WHERE schemaname='public'")
    assert drawn == {r["tablename"] for r in rows} - {"alembic_version"}


async def test_allowed_values_match_the_check_constraints(su: asyncpg.Connection) -> None:
    rows = await su.fetch(
        "SELECT conrelid::regclass::text t, (regexp_match(d, '^CHECK \\(\\((\\w+) = ANY'))[1] c,"
        " ARRAY(SELECT m[1] FROM regexp_matches(d, '''([^'']*)''', 'g') m) v"
        " FROM (SELECT conrelid, pg_get_constraintdef(oid) d FROM pg_constraint WHERE contype='c') x"
        " WHERE d ~ '^CHECK \\(\\(\\w+ = ANY \\(ARRAY\\['"
    )
    db = {(r["t"], r["c"]): set(r["v"]) for r in rows if r["t"] not in UNMAPPED}
    orm: dict[tuple[str, str], set[str]] = {}
    for mapper in Base.registry.mappers:
        for name, hint in get_type_hints(mapper.class_).items():
            if getattr(hint, "__origin__", None) is not Mapped:
                continue
            values = {v for v in _literals(hint) if v is not None}
            if values:
                orm[(mapper.class_.__tablename__, name)] = values
    assert orm == db and len(db) > 30


def _literals(hint: Any) -> set[Any]:
    found: set[Any] = set()
    for arg in get_args(hint):
        found |= _literals(arg) if get_args(arg) else ({arg} if isinstance(arg, str) else set())
    return found


async def test_foreign_keys_of_models_exist(su: asyncpg.Connection) -> None:
    rows = await su.fetch(
        "SELECT conrelid::regclass::text t, a.attname c, confrelid::regclass::text p, f.attname pc"
        " FROM pg_constraint k CROSS JOIN LATERAL unnest(conkey, confkey) AS u(a, b)"
        " JOIN pg_attribute a ON a.attrelid=conrelid AND a.attnum=u.a"
        " JOIN pg_attribute f ON f.attrelid=confrelid AND f.attnum=u.b WHERE contype='f'"
    )
    db = {(r["t"], r["c"], f"{r['p']}.{r['pc']}") for r in rows}
    db |= {(t, "group_id", "groups.id") for t, _, _ in db}  # through companies (id, group_id)
    for table in Base.metadata.tables.values():
        for fk in table.foreign_keys:
            assert (table.name, fk.parent.name, fk.target_fullname) in db


@pytest.fixture
async def company(su: asyncpg.Connection, world: World) -> tuple[UUID, UUID, UUID]:
    g, c = world.g[0], world.c[0][0]
    return g, c, await add_user(su, "company", g, c)


async def test_orm_round_trip_under_rls(
    su: asyncpg.Connection, world: World, company: tuple[UUID, UUID, UUID]
) -> None:
    g, c, me = company
    get_engine.cache_clear()
    insurer = Insurer(name=f"I {uuid4()}")
    async with tenant_session(TenantContext(uuid4(), "platform")) as s:
        s.add(insurer)
    ctx = TenantContext(me, "company", g, c)
    async with tenant_session(ctx) as s:
        kind = (await s.scalars(select(PolicyType).where(PolicyType.code == "FIRE"))).one()
        assert kind.erp_feeds == ["org", "assets", "inventory"]
        plant = Plant(group_id=g, company_id=c, erp_plant_code="1", name="P")
        policy = Policy(
            group_id=g,
            company_id=c,
            policy_no="P1",
            policy_type_id=kind.id,
            insurer_id=insurer.id,
            period_from=date(2026, 1, 1),
            period_to=date(2026, 12, 31),
            sum_insured=100,
        )
        s.add_all([plant, policy])
        await s.flush()
        assert plant.created_by == me and plant.created_at and policy.status == "draft"
        plant.name = "Q"
        await s.flush()
        assert plant.updated_by == me and plant.updated_at


async def test_orm_writes_rows_it_cannot_read(
    su: asyncpg.Connection, world: World, company: tuple[UUID, UUID, UUID]
) -> None:
    g, c, mate = company
    get_engine.cache_clear()
    async with tenant_session(TenantContext(uuid4(), "company", g, c)) as s:
        s.add(Notification(user_id=mate, type="t", title="t"))
    async with tenant_session(TenantContext(None, None)) as s:
        s.add(
            AuditLog(
                action="auth.signin_failed", entity_type="users", group_id=g, company_id=c, entity_id=mate
            )
        )
    assert await su.fetchval("SELECT count(*) FROM notifications WHERE user_id=$1", mate) == 1
    assert await su.fetchval("SELECT count(*) FROM audit_log WHERE entity_id=$1", mate) == 1
