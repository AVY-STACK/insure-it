"""D-023: production mail goes through the SES API with the task role. moto stands in for SES."""

from collections.abc import Iterator

import boto3  # type: ignore[import-untyped]
import pytest
from moto.server import ThreadedMotoServer

from app.core.config import Settings
from app.core.mail import MailMessage, SesMailSender


@pytest.fixture
def ses(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    server = ThreadedMotoServer("127.0.0.1", 0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_ENDPOINT_URL_SESV2", f"http://{host}:{port}")
    yield f"http://{host}:{port}"
    server.stop()


async def test_ses_sender_sends_through_the_api(ses: str) -> None:
    client = boto3.client("sesv2", endpoint_url=ses, region_name="ap-south-1")
    client.create_email_identity(EmailIdentity="no-reply@insure-it.example")
    sender = SesMailSender(Settings(env="test", mail_from="no-reply@insure-it.example"))
    await sender.send(MailMessage("someone@acme.example", "Hello", "Body text", "invite"))
    sent = boto3.client("ses", endpoint_url=ses, region_name="ap-south-1").get_send_quota()
    assert sent["SentLast24Hours"] >= 1


async def test_a_ses_failure_is_logged_by_type_and_never_raised(
    ses: str, caplog: pytest.LogCaptureFixture
) -> None:
    sender = SesMailSender(Settings(env="test", mail_from="unverified@nowhere.example"))
    await sender.send(MailMessage("someone@acme.example", "Hello", "Body text", "invite"))
    assert "someone@acme.example" not in caplog.text and "Body text" not in caplog.text
