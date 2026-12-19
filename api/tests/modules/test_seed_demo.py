"""`python -m app.seed demo`: runs in its own throwaway database so it cannot disturb other tests."""

import os
import subprocess
import sys

import asyncpg
import pytest

from tests.conftest import API, PORT, dsn

DB = "insureit_seed_demo"


def run(*args: str, env_name: str = "local") -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("INSUREIT_")}
    env["INSUREIT_ENV"] = env_name
    for var, role in (("DATABASE_URL", "app_user"), ("WORKER_DATABASE_URL", "app_worker"),
                      ("OWNER_DATABASE_URL", "app_owner")):  # fmt: skip
        env[f"INSUREIT_{var}"] = f"postgresql+asyncpg://{role}@127.0.0.1:{PORT}/{DB}"
    return subprocess.run(
        [sys.executable, *args], cwd=API, env=env, capture_output=True, text=True, check=False
    )


@pytest.fixture
async def demo_db():  # type: ignore[no-untyped-def]
    admin = await asyncpg.connect(dsn("postgres", "postgres"))
    await admin.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
    await admin.execute(f"CREATE DATABASE {DB} OWNER app_owner")
    await admin.close()
    su = await asyncpg.connect(dsn("postgres", DB))
    await su.execute("ALTER SCHEMA public OWNER TO app_owner")
    await su.close()
    assert run("-m", "alembic", "upgrade", "head").returncode == 0
    yield
    admin = await asyncpg.connect(dsn("postgres", "postgres"))
    await admin.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
    await admin.close()


async def test_demo_seed_creates_data_once(demo_db: None) -> None:
    first = run("-m", "app.seed", "demo")
    assert first.returncode == 0, first.stderr
    again = run("-m", "app.seed", "demo")
    assert again.returncode == 0 and "already exists" in again.stdout
    su = await asyncpg.connect(dsn("postgres", DB))
    try:
        assert await su.fetchval("SELECT count(*) FROM groups WHERE alias = 'DEMO' AND is_demo") == 1
        assert await su.fetchval("SELECT count(*) FROM companies WHERE is_demo") == 2
        assert (
            await su.fetchval("SELECT count(*) FROM plants WHERE company_id IN (SELECT id FROM companies)")
            == 4
        )
        assert await su.fetchval("SELECT count(*) FROM policies WHERE status = 'active'") == 4
        assert await su.fetchval("SELECT count(*) FROM subscriptions WHERE status = 'active'") == 2
        assert (
            await su.fetchval("SELECT count(*) FROM users WHERE status <> 'active' OR password_hash IS NULL")
            == 0
        )
        assert await su.fetchval("SELECT count(*) FROM consent_records") == await su.fetchval(
            "SELECT count(*) FROM users"
        )
        assert await su.fetchval("SELECT count(*) FROM consent_notices WHERE effective_from IS NOT NULL") == 1
    finally:
        await su.close()


async def test_demo_seed_refuses_production(demo_db: None) -> None:
    out = run("-m", "app.seed", "demo", env_name="production")
    assert out.returncode != 0
