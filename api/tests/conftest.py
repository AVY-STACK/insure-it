import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import asyncpg
import pytest

API = Path(__file__).parent.parent
PORT = os.environ.get("PG_PORT", "55432")
DB = os.environ.get("PG_TEST_DB", "insureit_test")
for var, role in (
    ("DATABASE_URL", "app_user"),
    ("WORKER_DATABASE_URL", "app_worker"),
    ("OWNER_DATABASE_URL", "app_owner"),
):
    os.environ[f"INSUREIT_{var}"] = f"postgresql+asyncpg://{role}@127.0.0.1:{PORT}/{DB}"
os.environ["INSUREIT_ENV"] = "test"


def dsn(role: str, db: str = DB) -> str:
    return f"postgresql://{role}@127.0.0.1:{PORT}/{db}"


def alembic(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=API, check=True)


@pytest.fixture(scope="session", autouse=True)
async def database() -> AsyncIterator[None]:
    admin = await asyncpg.connect(dsn("postgres", "postgres"))
    await admin.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
    await admin.execute(f"CREATE DATABASE {DB} OWNER app_owner")
    await admin.close()
    su = await asyncpg.connect(dsn("postgres"))
    await su.execute("ALTER SCHEMA public OWNER TO app_owner")
    await su.close()
    alembic("upgrade", "head")
    yield


@pytest.fixture
async def su() -> AsyncIterator[asyncpg.Connection]:
    """Superuser connection: test set-up only, never used by the application."""
    conn = await asyncpg.connect(dsn("postgres"))
    yield conn
    await conn.close()
