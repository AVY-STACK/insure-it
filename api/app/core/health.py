"""Liveness and readiness. Checks are plain async callables so S3 and SQS probes can be injected."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.db import get_engine

log = logging.getLogger("app.health")
Check = Callable[[], Awaitable[None]]
CHECK_TIMEOUT_SECONDS = 2.0


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "fail"]]


async def db_check() -> None:
    async with get_engine().connect() as conn:
        await conn.execute(text("SELECT 1"))


async def _run(name: str, check: Check) -> Literal["ok", "fail"]:
    try:
        await asyncio.wait_for(check(), CHECK_TIMEOUT_SECONDS)
    except Exception as exc:  # any failure means not ready; the reason is never returned to the caller
        log.warning("readiness_check_failed", extra={"check": name, "error_type": type(exc).__name__})
        return "fail"
    return "ok"


def health_router(checks: Mapping[str, Check]) -> APIRouter:
    router = APIRouter(tags=["health"])

    @router.get("/healthz", response_model=Liveness)
    async def healthz() -> Liveness:
        return Liveness()

    @router.get("/readyz", response_model=Readiness, responses={503: {"model": Readiness}})
    async def readyz(response: Response) -> Readiness:
        names = list(checks)
        results = await asyncio.gather(*(_run(n, checks[n]) for n in names))
        outcome = dict(zip(names, results, strict=True))
        ready = all(v == "ok" for v in outcome.values())
        if not ready:
            response.status_code = 503
        return Readiness(status="ready" if ready else "not_ready", checks=outcome)

    return router
