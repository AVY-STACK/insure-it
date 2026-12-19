"""Feed sources: how BEAM-independent portal code obtains feed rows, now from uploads, later from ERP APIs.

Callers depend only on `FeedSource`. `fetch(feed, as_on)` returns the validated rows of the feed that were
current on `as_on` (latest loaded sync on or before that date). It is async because both real
implementations do I/O (database for uploads, HTTPS for ERP APIs)."""

from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from typing import Protocol

from app.modules.data_uploads.feeds import FeedName
from app.modules.data_uploads.validation import Row

RowLoader = Callable[[str, date], Awaitable[Sequence[Row]]]


class FeedSource(Protocol):
    async def fetch(self, feed: FeedName, as_on: date) -> Sequence[Row]: ...


class UploadSource:
    """Rows come from data previously loaded from uploaded files. The service layer injects `loader`,
    a coroutine that reads the loaded rows (the data_uploads package itself never touches the database)."""

    def __init__(self, loader: RowLoader) -> None:
        self._loader = loader

    async def fetch(self, feed: FeedName, as_on: date) -> Sequence[Row]:
        return await self._loader(feed, as_on)


class SapApiSource:
    """Stub for the SAP S/4HANA connector (erp_connections.source = 'api'). Not built in this release.

    A real implementation will authenticate with credentials from Secrets Manager scoped to the company,
    call released SAP APIs for the feed, map the response to the same `Row` shape as the feed definition in
    `feeds.py`, and be idempotent and retry-safe. API names and sample payloads are to be supplied by the
    tech lead; none are assumed here."""

    async def fetch(self, feed: FeedName, as_on: date) -> Sequence[Row]:
        raise NotImplementedError("SAP API connector is not implemented in this build.")
