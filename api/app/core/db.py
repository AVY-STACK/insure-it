from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.context import TenantContext, apply_context


@lru_cache
def get_engine(worker: bool = False) -> AsyncEngine:
    s = get_settings()
    s.require_tls("worker_database_url" if worker else "database_url")
    return create_async_engine(s.worker_database_url if worker else s.database_url, pool_pre_ping=True)


@asynccontextmanager
async def tenant_session(ctx: TenantContext, *, worker: bool = False) -> AsyncIterator[AsyncSession]:
    """One transaction with the tenant context applied. Commits on success, rolls back on error."""
    factory = async_sessionmaker(get_engine(worker), expire_on_commit=False)
    async with factory() as session, session.begin():
        await apply_context(session, ctx)
        yield session
