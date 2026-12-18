"""TEST ONLY. Accepts every mail over SMTP, delivers none, and serves them over HTTP.

The HTTP API is the small part of Mailpit's that the tests use, so the same helpers work against
Mailpit in Docker Compose.
"""

import email
import email.policy
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr
from typing import Any

from aiohttp import web
from aiosmtpd.smtp import SMTP, Envelope, Session

MAX_MESSAGE = 40 * 1024 * 1024  # SES accepts up to 40 MB
Checks = dict[str, Callable[[], Awaitable[None]]]


def _address(value: str) -> dict[str, str]:
    name, address = parseaddr(value)
    return {"Name": name, "Address": address}


class StoredMail:
    def __init__(self, raw: bytes, sender: str, recipients: list[str]) -> None:
        self.id = uuid.uuid4().hex
        self.raw, self.sender, self.recipients = raw, sender, recipients
        self.created = datetime.now(UTC).isoformat()
        message = email.message_from_bytes(raw, policy=email.policy.default)
        assert isinstance(message, EmailMessage)
        self.message = message
        self.attachments = list(message.iter_attachments())

    def _list(self, header: str) -> list[dict[str, str]]:
        values = [str(v) for v in self.message.get_all(header, [])]
        return [{"Name": n, "Address": a} for n, a in getaddresses(values)]

    def _body(self, kind: str) -> str:
        part = self.message.get_body(preferencelist=(kind,))
        return str(part.get_content()) if part else ""

    def summary(self) -> dict[str, Any]:
        shown = {a["Address"].lower() for h in ("To", "Cc") for a in self._list(h)}
        return {
            "ID": self.id,
            "MessageID": str(self.message.get("Message-ID", "")).strip("<> "),
            "From": _address(str(self.message.get("From", self.sender))),
            "To": self._list("To"),
            "Cc": self._list("Cc"),
            "Bcc": [{"Name": "", "Address": r} for r in self.recipients if r.lower() not in shown],
            "ReplyTo": self._list("Reply-To"),
            "Subject": str(self.message.get("Subject", "")),
            "Created": self.created,
            "Size": len(self.raw),
            "Attachments": len(self.attachments),
        }

    def detail(self) -> dict[str, Any]:
        files = [
            {
                "PartID": str(i),
                "FileName": a.get_filename() or "",
                "ContentType": a.get_content_type(),
                "Size": len(a.get_payload(decode=True) or b""),
            }
            for i, a in enumerate(self.attachments)
        ]
        return self.summary() | {
            "Date": str(self.message.get("Date", "")),
            "Text": self._body("plain"),
            "HTML": self._body("html"),
            "Attachments": files,
        }


class MailSink:
    def __init__(self, checks: Checks | None = None) -> None:
        self.messages: list[StoredMail] = []  # newest first, like Mailpit
        self._checks = checks or {}
        self._runner: web.AppRunner | None = None

    # aiosmtpd handler hook: the name is fixed by the library.
    async def handle_DATA(self, server: SMTP, session: Session, envelope: Envelope) -> str:  # noqa: N802
        content = envelope.content
        raw = content if isinstance(content, bytes) else (content or "").encode()
        self.messages.insert(0, StoredMail(raw, envelope.mail_from or "", list(envelope.rcpt_tos)))
        return "250 Message accepted for delivery"

    def smtp(self) -> SMTP:
        return SMTP(self, data_size_limit=MAX_MESSAGE, enable_SMTPUTF8=True, hostname="mail-sink.test")

    async def start_http(self, host: str, port: int) -> None:
        app = web.Application()
        app.add_routes(
            [
                web.get("/livez", self._live),
                web.get("/readyz", self._ready),
                web.get("/api/v1/messages", self._list),
                web.delete("/api/v1/messages", self._clear),
                web.get("/api/v1/message/{id}", self._detail),
                web.get("/api/v1/message/{id}/raw", self._raw),
                web.get("/api/v1/message/{id}/part/{part}", self._part),
            ]
        )
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, host, port).start()

    async def stop_http(self) -> None:
        if self._runner:
            await self._runner.cleanup()

    def _find(self, request: web.Request) -> StoredMail:
        for m in self.messages:
            if m.id == request.match_info["id"]:
                return m
        raise web.HTTPNotFound(text="no such message")

    async def _live(self, _: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def _ready(self, _: web.Request) -> web.Response:
        """Healthy only when every stand-in answers. Waits on this URL therefore cover the whole stack."""
        result: dict[str, str] = {}
        for name, check in self._checks.items():
            try:
                await check()
                result[name] = "ok"
            except Exception as exc:
                result[name] = f"failed: {type(exc).__name__}: {exc}"
        healthy = all(v == "ok" for v in result.values())
        return web.json_response(result, status=200 if healthy else 503)

    async def _list(self, request: web.Request) -> web.Response:
        try:
            start, limit = (int(request.query.get(k, d)) for k, d in (("start", "0"), ("limit", "50")))
        except ValueError as exc:
            raise web.HTTPBadRequest(text="start and limit must be numbers") from exc
        page = self.messages[max(start, 0) :][: max(limit, 0)]
        return web.json_response({"total": len(self.messages), "messages": [m.summary() for m in page]})

    async def _clear(self, _: web.Request) -> web.Response:
        self.messages.clear()
        return web.Response(text="ok")

    async def _detail(self, request: web.Request) -> web.Response:
        return web.json_response(self._find(request).detail())

    async def _raw(self, request: web.Request) -> web.Response:
        return web.Response(body=self._find(request).raw, content_type="text/plain")

    async def _part(self, request: web.Request) -> web.Response:
        mail, part = self._find(request), request.match_info["part"]
        if not part.isdecimal() or int(part) >= len(mail.attachments):
            raise web.HTTPNotFound(text="no such part")
        body = mail.attachments[int(part)].get_payload(decode=True)
        return web.Response(
            body=body if isinstance(body, bytes) else b"", content_type="application/octet-stream"
        )
