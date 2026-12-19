"""clamd INSTREAM client. Only an explicit `stream: OK` means clean; anything else is an error or a find
(F-5). A scanner that is down, slow or answers something unknown leaves the file pending."""

import asyncio
import struct

from app.core.config import Settings, get_settings

CHUNK = 64 * 1024
TIMEOUT = 30.0


class ScannerUnavailable(Exception):
    """The scan did not complete. The caller retries later; the file is never treated as clean."""


class Clamd:
    def __init__(self, settings: Settings | None = None) -> None:
        s = settings or get_settings()
        self._host, self._port = s.clamav_host, s.clamav_port

    async def _talk(self, command: bytes, data: bytes | None) -> str:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(self._host, self._port), TIMEOUT)
        except (OSError, TimeoutError) as exc:
            raise ScannerUnavailable("connect") from exc
        try:
            writer.write(b"z" + command + b"\0")
            if data is not None:
                for i in range(0, len(data), CHUNK):
                    chunk = data[i : i + CHUNK]
                    writer.write(struct.pack(">I", len(chunk)) + chunk)
                writer.write(struct.pack(">I", 0))
            await writer.drain()
            reply = await asyncio.wait_for(reader.readuntil(b"\0"), TIMEOUT)
        except (OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
            raise ScannerUnavailable("io") from exc
        finally:
            writer.close()
        return reply.rstrip(b"\0").decode("ascii", "replace").strip()

    async def ping(self) -> None:
        if await self._talk(b"PING", None) != "PONG":
            raise ScannerUnavailable("ping")

    async def scan(self, data: bytes) -> bool:
        """True if infected, False if clean. Raises ScannerUnavailable for anything else."""
        reply = await self._talk(b"INSTREAM", data)
        if reply == "stream: OK":
            return False
        if reply.endswith("FOUND"):
            return True
        raise ScannerUnavailable("reply")
