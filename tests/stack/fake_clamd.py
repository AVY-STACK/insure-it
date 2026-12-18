"""TEST ONLY. Speaks the clamd protocol (PING, VERSION, INSTREAM) and flags only the EICAR test string.

It is not a virus scanner. A "clean" answer proves the app's scan flow, never that a file is safe.
"""

import asyncio
import struct

# Split so that virus scanners and secret scanners do not flag this source file.
EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" + b"!$H+H*"
SIGNATURE = b"Eicar-Test-Signature"
DEFAULT_MAX_STREAM = 100 * 1024 * 1024  # clamd's StreamMaxLength default


class FakeClamd:
    def __init__(self, max_stream: int = DEFAULT_MAX_STREAM) -> None:
        self._max = max_stream
        self._server: asyncio.Server | None = None

    async def start(self, host: str, port: int) -> None:
        self._server = await asyncio.start_server(self._handle, host, port)

    def stop(self) -> None:
        if self._server:
            self._server.close()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            # zCOMMAND\0, nCOMMAND\n or the old COMMAND\n. Replies use the same terminator.
            first = await reader.readexactly(1)
            end = b"\0" if first == b"z" else b"\n"
            rest = (await reader.readuntil(end))[:-1]
            command = (rest if first in b"zn" else first + rest).strip()
            writer.write(await self._reply(command, reader) + end)
            await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            pass  # The client went away or sent nonsense. clamd just drops the connection too.
        finally:
            writer.close()

    async def _reply(self, command: bytes, reader: asyncio.StreamReader) -> bytes:
        if command == b"PING":
            return b"PONG"
        if command == b"VERSION":
            return b"FakeClamd TEST-ONLY"
        if command == b"INSTREAM":
            return await self._scan(reader)
        return b"UNKNOWN COMMAND"

    async def _scan(self, reader: asyncio.StreamReader) -> bytes:
        total, tail, found = 0, b"", False
        while size := struct.unpack(">I", await reader.readexactly(4))[0]:
            total += size
            if total > self._max:
                return b"INSTREAM size limit exceeded. ERROR"
            window = tail + await reader.readexactly(size)
            found = found or EICAR in window
            tail = window[-(len(EICAR) - 1) :]  # the string may straddle two chunks
        return b"stream: " + SIGNATURE + b" FOUND" if found else b"stream: OK"
