"""Outgoing mail goes through `MailSender`. Services build a `MailMessage` and send it after their
transaction commits (a link must never be sent for a row that was rolled back). Tests use
`RecordingMailSender`. Addresses and bodies are never logged."""

import logging
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any, Protocol

import aiosmtplib
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from app.core.config import Settings, get_settings

log = logging.getLogger("app.mail")


@dataclass(frozen=True, slots=True)
class MailMessage:
    to: str
    subject: str
    body: str
    kind: str  # invite, password_reset, refresh_reuse, withdrawal ... for tests and metrics


class MailSender(Protocol):
    async def send(self, message: MailMessage) -> None: ...


@dataclass
class RecordingMailSender:
    sent: list[MailMessage] = field(default_factory=list)

    async def send(self, message: MailMessage) -> None:
        self.sent.append(message)

    def last(self, kind: str) -> MailMessage:
        return next(m for m in reversed(self.sent) if m.kind == kind)


class SmtpMailSender:
    """SMTP (Amazon SES SMTP endpoint in AWS, Mailpit locally). A failure is logged by type only."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or get_settings()

    async def send(self, message: MailMessage) -> None:
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = self._s.mail_from, message.to, message.subject
        mail.set_content(message.body)
        try:
            await aiosmtplib.send(
                mail,
                hostname=self._s.smtp_host,
                port=self._s.smtp_port,
                username=self._s.smtp_user or None,
                password=self._s.smtp_password.get_secret_value() or None,
                start_tls=self._s.smtp_starttls,
            )
        except (aiosmtplib.SMTPException, OSError) as exc:
            log.error("mail_failed", extra={"error_type": type(exc).__name__, "job": message.kind})


class SesMailSender:
    """Amazon SES API (SESv2) with the task role: no SMTP credential to store or rotate (D-023)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or get_settings()

    async def send(self, message: MailMessage) -> None:
        import aioboto3  # only the SES backend needs it

        session = aioboto3.Session()
        try:
            async with session.client("sesv2", region_name=self._s.aws_region) as ses:
                args: dict[str, Any] = {
                    "FromEmailAddress": self._s.mail_from,
                    "Destination": {"ToAddresses": [message.to]},
                    "Content": {
                        "Simple": {
                            "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                            "Body": {"Text": {"Data": message.body, "Charset": "UTF-8"}},
                        }
                    },
                }
                if self._s.ses_configuration_set:
                    args["ConfigurationSetName"] = self._s.ses_configuration_set
                await ses.send_email(**args)
        except (BotoCoreError, ClientError) as exc:
            log.error("mail_failed", extra={"error_type": type(exc).__name__, "job": message.kind})


def configured_mail_sender(settings: Settings | None = None) -> MailSender:
    """The sender the running environment is configured for: the SES API in AWS (D-023), SMTP locally."""
    s = settings or get_settings()
    return SesMailSender(s) if s.mail_backend == "ses" else SmtpMailSender(s)
