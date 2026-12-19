"""S3 access (aioboto3). Objects are never public: the API signs short URLs after an authorisation check.

Uploads go to a quarantine prefix. The PUT URL binds the declared size, content type and SHA-256 checksum
(and the SSE-KMS headers when a key is configured) into the signature, and `If-None-Match: *` so that an
existing object cannot be overwritten. The worker later copies the scanned version to the tenant key.
Signed URLs are never logged."""

import base64
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import aioboto3
from botocore.config import Config  # type: ignore[import-untyped]

from app.core.config import Settings, get_settings

log = logging.getLogger("app.storage")
PUT_SECONDS = 300
DOWNLOAD_SECONDS = 300
PLATFORM_DOWNLOAD_SECONDS = 60  # U-4: platform access ends with the grant, so URLs stay short
MAX_READ_BYTES = 26 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class SignedPut:
    url: str
    headers: dict[str, str]
    expires_in: int


@dataclass(frozen=True, slots=True)
class ObjectInfo:
    size: int
    version_id: str | None


def b64_sha256(hex_digest: str) -> str:
    return base64.b64encode(bytes.fromhex(hex_digest)).decode()


def attachment_disposition(file_name: str) -> str:
    """`attachment` with an RFC 5987 encoded name: quotes, CRLF and Unicode cannot break out of the header."""
    safe = "".join(c if c.isalnum() or c in "._- " else "_" for c in file_name)[:120] or "file"
    return f"attachment; filename=\"{safe.encode('ascii', 'replace').decode()}\"; filename*=UTF-8''{quote(file_name[:120], safe='')}"  # noqa: E501


class Storage:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or get_settings()
        self._session = aioboto3.Session()

    @asynccontextmanager
    async def _client(self, *, public: bool = False) -> AsyncIterator[Any]:
        endpoint = (self._s.s3_public_endpoint_url if public else "") or self._s.s3_endpoint_url or None
        cfg = Config(signature_version="s3v4", s3={"addressing_style": "path" if endpoint else "auto"})
        async with self._session.client(
            "s3", region_name=self._s.aws_region, endpoint_url=endpoint, config=cfg
        ) as client:
            yield client

    @property
    def bucket(self) -> str:
        return self._s.s3_bucket_files

    async def presign_put(self, key: str, *, size: int, content_type: str, sha256_hex: str) -> SignedPut:
        params: dict[str, Any] = {
            "Bucket": self.bucket, "Key": key, "ContentLength": size, "ContentType": content_type,
            "ChecksumSHA256": b64_sha256(sha256_hex), "IfNoneMatch": "*",
        }  # fmt: skip
        headers = {
            "Content-Type": content_type, "Content-Length": str(size),
            "x-amz-checksum-sha256": b64_sha256(sha256_hex), "If-None-Match": "*",
        }  # fmt: skip
        if self._s.kms_key_id:
            params |= {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": self._s.kms_key_id}
            headers |= {
                "x-amz-server-side-encryption": "aws:kms",
                "x-amz-server-side-encryption-aws-kms-key-id": self._s.kms_key_id,
            }
        async with self._client(public=True) as c:
            url = await c.generate_presigned_url("put_object", Params=params, ExpiresIn=PUT_SECONDS)
        return SignedPut(url, headers, PUT_SECONDS)

    async def presign_get(
        self, key: str, *, file_name: str, content_type: str, version_id: str | None = None, expires: int
    ) -> str:
        params: dict[str, Any] = {
            "Bucket": self.bucket, "Key": key,
            "ResponseContentDisposition": attachment_disposition(file_name),
            "ResponseContentType": content_type,
        }  # fmt: skip
        if version_id:
            params["VersionId"] = version_id
        async with self._client(public=True) as c:
            return str(await c.generate_presigned_url("get_object", Params=params, ExpiresIn=expires))

    async def head(self, key: str) -> ObjectInfo | None:
        async with self._client() as c:
            try:
                r = await c.head_object(Bucket=self.bucket, Key=key)
            except c.exceptions.ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                    return None
                raise
        return ObjectInfo(int(r["ContentLength"]), r.get("VersionId"))

    async def read(self, key: str, version_id: str | None, limit: int = MAX_READ_BYTES) -> bytes:
        async with self._client() as c:
            args: dict[str, Any] = {"Bucket": self.bucket, "Key": key}
            if version_id:
                args["VersionId"] = version_id
            r = await c.get_object(**args)
            data: bytes = await r["Body"].read(limit + 1)
        if len(data) > limit:
            raise ValueError("object larger than the read limit")
        return data

    async def copy(self, src_key: str, src_version: str | None, dst_key: str) -> None:
        src: dict[str, Any] = {"Bucket": self.bucket, "Key": src_key}
        if src_version:
            src["VersionId"] = src_version
        extra: dict[str, Any] = {}
        if self._s.kms_key_id:
            extra = {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": self._s.kms_key_id}
        async with self._client() as c:
            await c.copy_object(Bucket=self.bucket, Key=dst_key, CopySource=src, **extra)

    async def delete_all_versions(self, key: str) -> int:
        """Remove every version and delete marker of `key` by VersionId (F-8). Returns how many."""
        removed = 0
        async with self._client() as c:
            paginator = c.get_paginator("list_object_versions")
            async for page in paginator.paginate(Bucket=self.bucket, Prefix=key):
                for v in [*page.get("Versions", []), *page.get("DeleteMarkers", [])]:
                    if v["Key"] != key:
                        continue
                    await c.delete_object(Bucket=self.bucket, Key=key, VersionId=v["VersionId"])
                    removed += 1
        return removed

    async def ping(self) -> None:
        async with self._client() as c:
            await c.head_bucket(Bucket=self.bucket)
