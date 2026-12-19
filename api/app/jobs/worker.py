"""The one worker entry point (D-024): `python -m app.jobs.worker`.

Messages carry a job type, a record ID and the request ID. The handler for the type finds the tenant from
the database (never from the message) and opens its own tenant transaction as the worker role. Handlers
are idempotent, so a duplicate delivery has one effect. A failure leaves the message on the queue with a
growing delay; after five receives the queue's redrive policy moves it to the dead-letter queue (alarm)."""

import asyncio
import logging
import signal
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.core.queue import JobQueue, Message
from app.core.scanner import Clamd
from app.core.storage import Storage

if TYPE_CHECKING:
    from app.core.config import Settings

log = logging.getLogger("app.jobs")
MAX_RECEIVES = 5
MAX_BACKOFF = 900


@dataclass
class Services:
    storage: Storage
    scanner: Clamd
    queue: JobQueue


class Retry(Exception):
    """Try again later without counting as a failure of the handler's own logic."""

    def __init__(self, seconds: int = 30) -> None:
        super().__init__("retry")
        self.seconds = seconds


Handler = Callable[[Message, Services], Awaitable[None]]
REGISTRY: dict[str, Handler] = {}


def job(name: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        if name in REGISTRY:
            raise ValueError(f"job {name} is registered twice")
        REGISTRY[name] = fn
        return fn

    return register


def backoff(receive_count: int) -> int:
    return min(MAX_BACKOFF, 30 * 2 ** max(receive_count - 1, 0))


async def process(msg: Message, services: Services) -> str:
    """Run one message. Returns done, retry, unknown or failed. Only done and unknown delete it."""
    handler = REGISTRY.get(msg.job)
    if handler is None:
        log.error("job_unknown", extra={"job": msg.job[:40]})
        return "unknown"  # a message nobody can run is dropped, not retried forever
    try:
        await handler(msg, services)
    except Retry as r:
        await services.queue.retry_later(msg.receipt, r.seconds)
        return "retry"
    except Exception as exc:  # the message returns after its delay; only the type is logged (W-5)
        log.error(
            "job_failed",
            extra={"job": msg.job, "error_type": type(exc).__name__, "attempt": msg.receive_count},
        )
        await services.queue.retry_later(msg.receipt, backoff(msg.receive_count))
        return "failed"
    await services.queue.done(msg.receipt)
    return "done"


async def run_once(services: Services, wait_seconds: int = 1) -> int:
    handled = 0
    for msg in await services.queue.receive(wait_seconds):
        if msg is None:
            continue
        if await process(msg, services) in {"done", "unknown"}:
            handled += 1
    return handled


async def run_forever(services: Services, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await run_once(services, wait_seconds=10)
        except Exception as exc:  # queue unreachable: wait and try again
            log.error("worker_poll_failed", extra={"error_type": type(exc).__name__})
            await asyncio.sleep(5)


def services_from(settings: "Settings | None" = None) -> Services:
    from app.core.config import get_settings

    s = settings or get_settings()
    return Services(Storage(s), Clamd(s), JobQueue(s))


def main() -> None:
    from app.core.logs import configure_logging
    from app.jobs import documents  # noqa: F401  # registers its jobs

    configure_logging()

    async def go() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        await run_forever(services_from(), stop)

    asyncio.run(go())


if __name__ == "__main__":
    main()
