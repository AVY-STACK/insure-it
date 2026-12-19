"""SQS for job messages (D-024). A message holds the job type, a record ID and the request ID: no tenant
fields and no personal data (W-1, W-5). The worker finds the tenant from the database."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import aioboto3

from app.core.config import Settings, get_settings


@dataclass(frozen=True, slots=True)
class Message:
    receipt: str
    job: str
    record_id: UUID
    request_id: UUID | None
    receive_count: int


class JobQueue:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or get_settings()
        self._session = aioboto3.Session()

    @asynccontextmanager
    async def _client(self) -> AsyncIterator[Any]:
        async with self._session.client(
            "sqs", region_name=self._s.aws_region, endpoint_url=self._s.sqs_endpoint_url or None
        ) as c:
            yield c

    @property
    def url(self) -> str:
        return self._s.sqs_jobs_queue_url

    async def send(self, job: str, record_id: UUID, request_id: UUID | None = None) -> None:
        body = {"job": job, "id": str(record_id), "request_id": str(request_id) if request_id else None}
        async with self._client() as c:
            await c.send_message(QueueUrl=self.url, MessageBody=json.dumps(body, separators=(",", ":")))

    async def receive(self, wait_seconds: int = 10, limit: int = 5) -> list[Message | None]:
        """Valid messages, and `None` for each one that cannot be parsed (the caller deletes those)."""
        async with self._client() as c:
            r = await c.receive_message(
                QueueUrl=self.url, MaxNumberOfMessages=limit, WaitTimeSeconds=wait_seconds,
                AttributeNames=["ApproximateReceiveCount"],
            )  # fmt: skip
            out: list[Message | None] = []
            for m in r.get("Messages", []):
                try:
                    b = json.loads(m["Body"])
                    out.append(
                        Message(
                            m["ReceiptHandle"],
                            str(b["job"]),
                            UUID(b["id"]),
                            UUID(b["request_id"]) if b.get("request_id") else None,
                            int(m.get("Attributes", {}).get("ApproximateReceiveCount", "1")),
                        )
                    )
                except (KeyError, ValueError, TypeError):
                    await c.delete_message(QueueUrl=self.url, ReceiptHandle=m["ReceiptHandle"])
                    out.append(None)
            return out

    async def done(self, receipt: str) -> None:
        async with self._client() as c:
            await c.delete_message(QueueUrl=self.url, ReceiptHandle=receipt)

    async def retry_later(self, receipt: str, seconds: int) -> None:
        async with self._client() as c:
            await c.change_message_visibility(
                QueueUrl=self.url, ReceiptHandle=receipt, VisibilityTimeout=seconds
            )

    async def ping(self) -> None:
        async with self._client() as c:
            await c.get_queue_attributes(QueueUrl=self.url, AttributeNames=["QueueArn"])
